package sender

import (
	"bytes"
	"context"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/base64"
	"encoding/binary"
	"encoding/pem"
	authdkim "github.com/emersion/go-msgauth/dkim"
	"net"
	"net/mail"
	"os"
	"strings"
	"testing"
	"time"
)

func installFeedbackTXT(t *testing.T, txt string) {
	t.Helper()
	socket, err := net.ListenPacket("udp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { socket.Close() })
	go func() {
		buffer := make([]byte, 4096)
		for {
			n, peer, err := socket.ReadFrom(buffer)
			if err != nil {
				return
			}
			query := append([]byte(nil), buffer[:n]...)
			offset := 12
			for offset < len(query) && query[offset] != 0 {
				offset += int(query[offset]) + 1
			}
			offset += 5
			if offset > len(query) {
				continue
			}
			data := []byte{}
			for text := txt; len(text) > 0; {
				size := len(text)
				if size > 255 {
					size = 255
				}
				data = append(data, byte(size))
				data = append(data, []byte(text[:size])...)
				text = text[size:]
			}
			reply := append([]byte(nil), query[:offset]...)
			binary.BigEndian.PutUint16(reply[2:4], 0x8180)
			binary.BigEndian.PutUint16(reply[6:8], 1)
			reply = append(reply, 0xc0, 0x0c, 0, 16, 0, 1, 0, 0, 0, 60, byte(len(data)>>8), byte(len(data)))
			reply = append(reply, data...)
			socket.WriteTo(reply, peer)
		}
	}()
	old := net.DefaultResolver
	net.DefaultResolver = &net.Resolver{PreferGo: true, Dial: func(ctx context.Context, network, address string) (net.Conn, error) {
		return net.Dial("udp", socket.LocalAddr().String())
	}}
	t.Cleanup(func() { net.DefaultResolver = old })
}

func arfFixture(path, recipient string) []byte {
	return []byte("From: Feedback <feedback@reports.example.invalid>\r\nTo: abuse@sender.invalid\r\nSubject: Synthetic feedback\r\nDate: Fri, 6 Nov 2026 12:00:00 +0000\r\nMessage-ID: <report-fixture@reports.example.invalid>\r\nMIME-Version: 1.0\r\nContent-Type: multipart/report; report-type=feedback-report; boundary=fixture-boundary\r\n\r\n" +
		"--fixture-boundary\r\nContent-Type: text/plain\r\n\r\nSynthetic report.\r\n" +
		"--fixture-boundary\r\nContent-Type: message/feedback-report\r\n\r\nFeedback-Type: abuse\r\nUser-Agent: Fixture/1\r\nVersion: 1\r\n" + recipient + "\r\n" +
		"--fixture-boundary\r\nContent-Type: text/rfc822-headers\r\n\r\nFrom: sender@example.invalid\r\nTo: owned@example.invalid\r\nMessage-ID: <original@sender.invalid>\r\nList-Unsubscribe: <https://tracking.invalid" + path + "?t=unsub&c=fixture-send&u=fixture-uid>\r\n\r\n" +
		"--fixture-boundary--\r\n")
}

func TestComplaintStructuredCurrentAndLegacyPaths(t *testing.T) {
	for _, path := range []string{"/l", "/api/track", "/public/click", "/web/follow", "/blog/update"} {
		t.Run(path, func(t *testing.T) {
			event, reason := complaintEvent(arfFixture(path, "Original-Rcpt-To: rfc822; owned@example.invalid\r\n"), func([]byte, mail.Header) bool { return true })
			if event == nil || reason != "verified" || event.CampID != "fixture-send" || event.UID != "fixture-uid" || event.Email != "owned@example.invalid" {
				t.Fatalf("incorrect report identity: %s", reason)
			}
		})
	}
}

func TestComplaintUnverifiedAndUnmatchedNeverBecomeEvents(t *testing.T) {
	for _, kind := range []string{"untrusted", "missing-original", "missing-recipient-identity", "wrong-type", "invalid-recipient", "not-report", "oversize"} {
		t.Run(kind, func(t *testing.T) {
			raw := arfFixture("/l", "Original-Rcpt-To: rfc822; owned@example.invalid\r\n")
			trusted := true
			switch kind {
			case "untrusted":
				trusted = false
			case "missing-original":
				raw = []byte(strings.Replace(string(raw), "text/rfc822-headers", "text/plain", 1))
			case "missing-recipient-identity":
				raw = []byte(strings.Replace(string(raw), "&u=fixture-uid", "", 1))
			case "wrong-type":
				raw = []byte(strings.Replace(string(raw), "Feedback-Type: abuse", "Feedback-Type: auth-failure", 1))
			case "invalid-recipient":
				raw = []byte(strings.Replace(string(raw), "rfc822; owned@example.invalid", "invalid recipient", 1))
			case "not-report":
				raw = []byte("From: someone@example.invalid\r\nContent-Type: text/plain\r\n\r\nContent-Type: message/feedback-report")
			case "oversize":
				raw = make([]byte, 10*1024*1024+1)
			}
			event, _ := complaintEvent(raw, func([]byte, mail.Header) bool { return trusted })
			if event != nil {
				t.Fatal("unverified or unmatched report produced a complaint")
			}
		})
	}
}

func TestComplaintWithoutProviderRecipientCanRetainOpaqueSendIdentity(t *testing.T) {
	event, reason := complaintEvent(arfFixture("/l", ""), func([]byte, mail.Header) bool { return true })
	if event == nil || reason != "verified" || event.Email != "" || event.UID != "fixture-uid" {
		t.Fatal("redacted identity was guessed or discarded")
	}
}

func TestUntrustedComplaintIsDurablyHeldWithoutSuppression(t *testing.T) {
	feedbackFixture(t)
	config.FeedbackTrustedDomains = nil
	if err := checkComplaint(arfFixture("/l", "")); err != nil {
		t.Fatal(err)
	}
	if recordCount(t, "records") != 0 || recordCount(t, "held") != 1 {
		t.Fatal("untrusted report not retained separately")
	}
	files, err := os.ReadDir(feedbackRoot + "/held")
	if err != nil {
		t.Fatal(err)
	}
	if len(files) != 2 {
		t.Fatal("raw report and metadata not both retained")
	}
}

func TestComplaintRequiresValidSignatureFromConfiguredDomain(t *testing.T) {
	feedbackFixture(t)
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	private := pem.EncodeToMemory(&pem.Block{Type: "RSA PRIVATE KEY", Bytes: x509.MarshalPKCS1PrivateKey(key)})
	settings := DKIMSettings{Selector: "fixture", Entries: map[string]*DKIMEntry{"reports.example.invalid": {Private: string(private)}}}
	settings.compile()
	raw := arfFixture("/l", "Original-Rcpt-To: rfc822; owned@example.invalid\r\n")
	signature, err := settings.Entries["reports.example.invalid"].dkimsign.GetSigHeader(raw)
	if err != nil {
		t.Fatal(err)
	}
	public, _ := x509.MarshalPKIXPublicKey(&key.PublicKey)
	installFeedbackTXT(t, "v=DKIM1; k=rsa; p="+base64.StdEncoding.EncodeToString(public))
	signed := append([]byte(signature), raw...)
	config.FeedbackTrustedDomains = []string{"reports.example.invalid"}
	if err := checkComplaint(signed); err != nil {
		t.Fatal(err)
	}
	if recordCount(t, "records") != 1 {
		t.Fatal("verified report did not become durable feedback")
	}

	// These variants must not borrow verification from a different signature,
	// authenticate a partial body, or change MIME interpretation after signing.
	for _, variant := range []string{
		"DKIM-Signature: v=1; d=reports.example.invalid; invalid\r\n" + string(signed),
		strings.Replace(string(signed), "v=1;", "v=1; l=1;", 1),
		strings.Replace(string(signed), "v=1;", "v=1; d=reports.example.invalid;", 1),
	} {
		message, err := mail.ReadMessage(strings.NewReader(variant))
		if err != nil {
			t.Fatal(err)
		}
		if complaintVerified([]byte(variant), message.Header) {
			t.Fatal("ambiguous/partial signature authenticated complaint")
		}
	}
	replay := append([]byte("Received: from synthetic-replay.invalid\r\n"), signed...)
	if err := checkComplaint(replay); err != nil {
		t.Fatal(err)
	}
	if recordCount(t, "records") != 1 {
		t.Fatal("unsigned transport header bypassed logical complaint deduplication")
	}
	changed := []byte(strings.Replace(string(signed), "owned@example.invalid", "other@example.invalid", 1))
	if err := checkComplaint(changed); err != nil {
		t.Fatal(err)
	}
	if recordCount(t, "records") != 1 || recordCount(t, "held") != 1 {
		t.Fatal("tampered report not held")
	}
	config.FeedbackTrustedDomains = []string{"other.example.invalid"}
	if err := checkComplaint(signed); err != nil {
		t.Fatal(err)
	}
	if recordCount(t, "records") != 1 {
		t.Fatal("unconfigured signer accepted")
	}
}

func TestComplaintSignatureExpirationUsesTheFullTimestamp(t *testing.T) {
	feedbackFixture(t)
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	public, _ := x509.MarshalPKIXPublicKey(&key.PublicKey)
	installFeedbackTXT(t, "v=DKIM1; k=rsa; p="+base64.StdEncoding.EncodeToString(public))
	config.FeedbackTrustedDomains = []string{"reports.example.invalid"}
	raw := arfFixture("/l", "Original-Rcpt-To: rfc822; owned@example.invalid\r\n")
	for _, expired := range []bool{false, true} {
		expiry := time.Now().Add(5 * time.Minute).Truncate(time.Minute)
		if expired {
			expiry = time.Now().Add(-time.Hour)
		}
		var signed bytes.Buffer
		options := authdkim.SignOptions{Domain: "reports.example.invalid", Selector: "fixture", Signer: key,
			HeaderKeys: []string{"from", "content-type"}, Expiration: expiry,
			HeaderCanonicalization: authdkim.CanonicalizationRelaxed, BodyCanonicalization: authdkim.CanonicalizationRelaxed}
		if err := authdkim.Sign(&signed, bytes.NewReader(raw), &options); err != nil {
			t.Fatal(err)
		}
		event, _ := complaintEvent(signed.Bytes(), complaintVerified)
		if expired && event != nil {
			t.Fatal("expired signature authenticated a complaint")
		}
		if !expired && event == nil {
			t.Fatal("future expiry was rejected based on its seconds component")
		}
	}
}
