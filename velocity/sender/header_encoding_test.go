package sender

import (
	"bytes"
	"encoding/json"
	"io"
	"mime"
	"mime/quotedprintable"
	"net/http"
	"net/http/httptest"
	"net/mail"
	"regexp"
	"strings"
	"testing"
)

var encodedWordPattern = regexp.MustCompile("=\\?[^?]+\\?[bBqQ]\\?[^?]*\\?=")

func TestEncodedSubjectsRoundTripAndUseValidWords(t *testing.T) {
	cases := []struct{ name, subject, encoding string }{
		{"received-question", "😟 A staff member ignored your behaviour policy - now what?", ""},
		{"received-resource", "Your SEMH Scorecard is ready! 🎉", ""},
		{"reserved-punctuation", "😟 spaces ? equals = underscore _ and tabs\t", "qp"},
		{"long-multibyte", strings.Repeat("日本語🙂 ", 35), "qp"},
		{"long-base64", strings.Repeat("é🙂 ", 50), "b64"},
		{"ascii", "A normal subject?", ""},
		{"ascii-qp", "An ASCII subject? = _", "qp"},
		{"ascii-base64", "An ASCII subject? = _", "b64"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			wire := string(encodeWord([]byte(tc.subject), tc.encoding))
			decoded, err := new(mime.WordDecoder).DecodeHeader(wire)
			if err != nil || decoded != tc.subject {
				t.Fatalf("subject failed MIME round trip: %q -> %q (%v)", wire, decoded, err)
			}
			words := encodedWordPattern.FindAllString(wire, -1)
			if hasNonASCII([]byte(tc.subject)) && len(words) == 0 {
				t.Fatalf("non-ASCII subject has no valid encoded word: %q", wire)
			}
			for _, word := range words {
				if len(word) > 75 {
					t.Fatalf("encoded word exceeds RFC 2047 limit: %d", len(word))
				}
				payload := word[strings.Index(word[2:], "?")+3:]
				payload = payload[strings.Index(payload, "?")+1 : len(payload)-2]
				if strings.ContainsAny(payload, " \t\r\n?") {
					t.Fatalf("invalid unescaped encoded-word character: %q", word)
				}
			}
		})
	}
}

func TestEncodedFromNameUsesValidMIME(t *testing.T) {
	for _, encoding := range []string{"", "qp", "b64"} {
		name := "Équipe, support? " + strings.Repeat("日本語 ", 18)
		wire := string(encodeFrom([]byte((&mail.Address{Name: name, Address: "sender@example.invalid"}).String()), encoding))
		address, err := mail.ParseAddress(wire)
		if err != nil || address.Name != name || address.Address != "sender@example.invalid" {
			t.Fatalf("From name failed round trip (%s): %q (%v)", encoding, wire, err)
		}
		for _, word := range encodedWordPattern.FindAllString(wire, -1) {
			if len(word) > 75 {
				t.Fatal("From encoded word exceeds RFC 2047 limit")
			}
		}
	}
}

func TestActualSMTPHeaderValuesCannotInjectFields(t *testing.T) {
	feedbackFixture(t)
	mainSender.MTAs = map[string]*MTA{"fixture-settings": {}}
	client, capture := transportFixture(t, "success")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var doc map[string]interface{}
		if err := json.NewDecoder(r.Body).Decode(&doc); err != nil {
			t.Error(err)
			w.WriteHeader(400)
			return
		}
		if strings.HasSuffix(r.URL.Path, "/finish") {
			json.NewEncoder(w).Encode(map[string]interface{}{"recorded": true, "attempt_id": doc["attempt_id"], "outcome": doc["outcome"]})
			return
		}
		json.NewEncoder(w).Encode(map[string]interface{}{"allowed": true, "attempt_id": doc["attempt_id"], "valid_for_ms": 2000})
	}))
	defer server.Close()
	config.UpstreamURL = server.URL
	value := "Owned\r\nBcc: injected@example.invalid\r\nX-Injected: yes"
	cmd := &SendAddrCmd{APICmd: APICmd{
		ID: "test", From: "sender@example.invalid", ReturnPath: "bounce@example.invalid",
		Subject:  strings.Repeat("😟 A policy? _ ", 70),
		Headers:  "From: {{!!from}}\nTo: owned@example.invalid\nSubject: {{!!subject}}\nX-Owned: {{!!to}}\nMIME-Version: 1.0\nContent-Type: text/html; charset=utf-8\nContent-Transfer-Encoding: quoted-printable",
		Template: "<p>{{!!to}}</p>",
	}}
	compileCmd(&cmd.APICmd)
	user := &TestUserData{Email: "owned@example.invalid", To: value, Cmd: cmd}
	connection := newSenderConn("127.0.0.1", "fixture")
	connection.conn = client
	settings := &MTASettings{IPDomains: map[string]*IPDomains{"127.0.0.1": {Domain: "sender.example.invalid"}}}
	result := connection.send(user, "fixture-settings", "fixture-map", settings, nil)
	if result.retry || result.deferflag {
		t.Fatalf("fixture did not hand off: %+v", result)
	}
	_, raw := capture.snapshot()
	message, err := mail.ReadMessage(strings.NewReader(raw))
	if err != nil {
		t.Fatal(err)
	}
	decodedSubject, err := new(mime.WordDecoder).DecodeHeader(message.Header.Get("Subject"))
	if err != nil || decodedSubject != cmd.Subject {
		t.Fatal("actual SMTP subject did not round trip")
	}
	for _, line := range strings.Split(strings.SplitN(raw, "\r\n\r\n", 2)[0], "\r\n") {
		if len(line) > 998 {
			t.Fatal("actual SMTP header line exceeds RFC 5322 limit")
		}
	}
	if message.Header.Get("Bcc") != "" || message.Header.Get("X-Injected") != "" {
		t.Fatal("contact data injected a separate message header")
	}
	if message.Header.Get("X-Owned") != strings.ReplaceAll(value, "\r\n", " ") {
		t.Fatal("safe header value was not preserved on a single line")
	}
	body, err := io.ReadAll(quotedprintable.NewReader(message.Body))
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Contains(body, []byte(value)) {
		t.Fatal("header sanitisation changed the ordinary HTML body")
	}
}
