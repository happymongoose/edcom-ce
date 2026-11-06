package sender

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"mime"
	"mime/multipart"
	"mime/quotedprintable"
	"net"
	"net/mail"
	"net/url"
	"path/filepath"
	"strings"
	"time"

	authdkim "github.com/emersion/go-msgauth/dkim"
)

// The trusted DKIM domains are explicit provider enrolment configuration.
// A recipient-domain allowlist, From header or copied link is not provenance.
func complaintVerified(raw []byte, header mail.Header) bool {
	// The pinned verifier selects its first parseable signature. Reject
	// multiple signatures so provenance and verification cannot select different ones.
	if len(header["Dkim-Signature"]) != 1 || len(header["Content-Type"]) != 1 || len(header["From"]) != 1 {
		return false
	}
	signature := header.Get("DKIM-Signature")
	tags := map[string]string{}
	for _, field := range strings.Split(signature, ";") {
		if strings.TrimSpace(field) == "" {
			continue
		}
		pair := strings.SplitN(strings.TrimSpace(field), "=", 2)
		if len(pair) != 2 {
			return false
		}
		key := strings.ToLower(strings.TrimSpace(pair[0]))
		if _, exists := tags[key]; exists {
			return false
		}
		tags[key] = strings.TrimSpace(pair[1])
	}
	// Partial body signatures do not authenticate the entire complaint.
	if _, partial := tags["l"]; partial {
		return false
	}
	if !strings.EqualFold(tags["a"], "rsa-sha256") {
		return false
	}
	covered := map[string]bool{}
	for _, name := range strings.Split(tags["h"], ":") {
		covered[strings.ToLower(strings.TrimSpace(name))] = true
	}
	if !covered["from"] || !covered["content-type"] {
		return false
	}
	domain := ""
	for _, field := range strings.Split(signature, ";") {
		parts := strings.SplitN(strings.TrimSpace(field), "=", 2)
		if len(parts) == 2 && strings.EqualFold(parts[0], "d") {
			domain = strings.ToLower(strings.TrimSpace(parts[1]))
		}
	}
	trusted := false
	for _, allowed := range config.FeedbackTrustedDomains {
		if domain != "" && domain == strings.ToLower(strings.TrimSpace(allowed)) {
			trusted = true
			break
		}
	}
	if !trusted {
		return false
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	verified, err := authdkim.VerifyWithOptions(bytes.NewReader(raw), &authdkim.VerifyOptions{
		MaxVerifications: 1,
		LookupTXT:        func(name string) ([]string, error) { return net.DefaultResolver.LookupTXT(ctx, name) },
	})
	return err == nil && len(verified) == 1 && verified[0].Err == nil && strings.EqualFold(verified[0].Domain, domain)
}

func decodeComplaintPart(part *multipart.Part) ([]byte, error) {
	var reader io.Reader = part
	switch strings.ToLower(part.Header.Get("Content-Transfer-Encoding")) {
	case "base64":
		reader = base64.NewDecoder(base64.StdEncoding, part)
	case "quoted-printable":
		reader = quotedprintable.NewReader(part)
	case "", "7bit", "8bit", "binary":
	default:
		return nil, errors.New("unsupported feedback encoding")
	}
	raw, err := io.ReadAll(io.LimitReader(reader, 1024*1024+1))
	if len(raw) > 1024*1024 {
		return nil, errors.New("feedback part exceeds limit")
	}
	return raw, err
}

func complaintEvent(raw []byte, verify func([]byte, mail.Header) bool) (*Event, string) {
	if len(raw) > 10*1024*1024 {
		return nil, "oversize_report"
	}
	message, err := mail.ReadMessage(bytes.NewReader(raw))
	if err != nil {
		return nil, "malformed_message"
	}
	kind, params, err := mime.ParseMediaType(message.Header.Get("Content-Type"))
	if err != nil || !strings.EqualFold(kind, "multipart/report") || !strings.EqualFold(params["report-type"], "feedback-report") {
		return nil, "not_feedback"
	}
	if !verify(raw, message.Header) {
		return nil, "unverified_report"
	}
	if params["boundary"] == "" {
		return nil, "malformed_report"
	}
	reader := multipart.NewReader(message.Body, params["boundary"])
	completed := false
	var report, original mail.Header
	for count := 0; count < 12; count++ {
		part, err := reader.NextPart()
		if err == io.EOF {
			completed = true
			break
		}
		if err != nil {
			return nil, "malformed_report"
		}
		partKind, _, err := mime.ParseMediaType(part.Header.Get("Content-Type"))
		if err != nil {
			part.Close()
			return nil, "malformed_part"
		}
		content, err := decodeComplaintPart(part)
		part.Close()
		if err != nil {
			return nil, "malformed_part"
		}
		switch strings.ToLower(partKind) {
		case "message/feedback-report":
			parsed, err := mail.ReadMessage(bytes.NewReader(append(content, []byte("\r\n\r\n")...)))
			if err != nil || report != nil {
				return nil, "conflicting_report"
			}
			report = parsed.Header
		case "message/rfc822", "text/rfc822-headers":
			parsed, err := mail.ReadMessage(bytes.NewReader(append(content, []byte("\r\n\r\n")...)))
			if err != nil || original != nil {
				return nil, "conflicting_original"
			}
			original = parsed.Header
		}
	}
	if !completed {
		if part, err := reader.NextPart(); err != io.EOF {
			if part != nil {
				part.Close()
			}
			return nil, "too_many_or_malformed_parts"
		}
	}
	if report == nil || original == nil || !strings.EqualFold(report.Get("Feedback-Type"), "abuse") {
		return nil, "unmatched_report"
	}
	if len(original["List-Unsubscribe"]) != 1 || len(report["Feedback-Type"]) != 1 || len(report["Original-Rcpt-To"]) > 1 {
		return nil, "ambiguous_identity"
	}
	linkHeader := original.Get("List-Unsubscribe")
	start := strings.Index(linkHeader, "<")
	end := strings.Index(linkHeader, ">")
	if start < 0 || end <= start {
		return nil, "unmatched_report"
	}
	link, err := url.Parse(linkHeader[start+1 : end])
	if err != nil || (link.Scheme != "https" && link.Scheme != "http") {
		return nil, "invalid_identifier"
	}
	var values url.Values
	switch link.Path {
	case "/", "/l", "/api/track", "/public/click", "/web/follow", "/blog/update":
		values = link.Query()
	default:
		values = decryptParams(link.Path)
	}
	if values == nil || values.Get("c") == "" || values.Get("c") == "test" || values.Get("u") == "" {
		return nil, "unmatched_report"
	}
	recipient := ""
	if originalRecipient := report.Get("Original-Rcpt-To"); originalRecipient != "" {
		parts := strings.SplitN(originalRecipient, ";", 2)
		if len(parts) != 2 || !strings.EqualFold(strings.TrimSpace(parts[0]), "rfc822") {
			return nil, "invalid_recipient"
		}
		address, err := mail.ParseAddress(strings.TrimSpace(parts[1]))
		if err != nil {
			return nil, "invalid_recipient"
		}
		recipient = strings.ToLower(address.Address)
	}
	event := &Event{Type: "complaint", UID: values.Get("u"), CampID: values.Get("c"), Email: recipient}
	if tracking := values.Get("r"); tracking != "" {
		event.SinkID, event.SettingsID, event.IP, event.Timestamp = mainSender.FindTrackingID(tracking)
		if event.SinkID == mainSender.GetSinkID() {
			event.SinkID = ""
		}
	}
	return event, "verified"
}

func retainComplaint(raw []byte, reason string) error {
	if err := feedbackDirs(); err != nil {
		return err
	}
	digest := sha256.Sum256(raw)
	id := hex.EncodeToString(digest[:])
	if err := atomicFeedbackFile(filepath.Join(feedbackRoot, "held", "complaint-"+id+".eml"), raw); err != nil {
		return err
	}
	metadata, _ := json.Marshal(map[string]interface{}{"kind": "complaint", "reason": reason, "sha256": id, "bytes": len(raw)})
	return atomicFeedbackFile(filepath.Join(feedbackRoot, "held", "complaint-"+id+".json"), metadata)
}

func checkComplaint(raw []byte) error {
	event, reason := complaintEvent(raw, complaintVerified)
	if reason == "not_feedback" {
		return nil
	}
	if event == nil {
		if err := retainComplaint(raw, reason); err != nil {
			return err
		}
		trace.Printf(":FEEDBACK:::Incoming report retained for review: %s", reason)
		return nil
	}
	identity, _ := json.Marshal([]string{"complaint", event.CampID, event.UID, event.Email})
	digest := sha256.Sum256(identity)
	queueEventID(hex.EncodeToString(digest[:]), *event)
	return nil
}
