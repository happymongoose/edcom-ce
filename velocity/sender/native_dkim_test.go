package sender

import (
	"bytes"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/pem"
	"io"
	"net/mail"
	"testing"
)

func TestCustomHeaderTemplatesProduceCompleteMessage(t *testing.T) {
	key, err := rsa.GenerateKey(rand.Reader, 1024)
	if err != nil {
		t.Fatal(err)
	}
	settings := DKIMSettings{Entries: map[string]*DKIMEntry{"example.invalid": {Private: string(pem.EncodeToMemory(&pem.Block{Type: "RSA PRIVATE KEY", Bytes: x509.MarshalPKCS1PrivateKey(key)}))}}}
	settings.compile()
	for _, ending := range []string{"", "\n", "\r\n", "\r\n\r\n", "\n\n\n"} {
		cmd := APICmd{Headers: "From: sender@example.invalid\nTo: owned@example.invalid\nSubject: Header framing\nList-Unsubscribe: <https://example.invalid/l>\nList-Unsubscribe-Post: List-Unsubscribe=One-Click" + ending}
		compileCmd(&cmd)
		raw := []byte(cmd.headerCompiled.ExecuteString(nil) + "Expected complete body.\r\n")
		message, err := mail.ReadMessage(bytes.NewReader(raw))
		if err != nil {
			t.Fatal(err)
		}
		body, _ := io.ReadAll(message.Body)
		if string(body) != "Expected complete body.\r\n" {
			t.Fatalf("header framing consumed body for %q", ending)
		}
		if _, err := settings.Entries["example.invalid"].dkimsign.GetSigHeader(raw); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := settings.Entries["example.invalid"].dkimsign.GetSigHeader([]byte("malformed header\r\n\r\nbody")); err == nil {
		t.Fatal("malformed message was signed")
	}
}
