package sender

import (
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"strings"
	"testing"
)

func TestPerDomainDKIMSelectorRoundTripsActualSettingsAndKeepsFallback(t *testing.T) {
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	private := string(pem.EncodeToMemory(&pem.Block{Type: "RSA PRIVATE KEY", Bytes: x509.MarshalPKCS1PrivateKey(key)}))
	original := SettingsCmd{DKIM: &DKIMSettings{Selector: "old", Entries: map[string]*DKIMEntry{
		"first.example":  {Private: private, Selector: "edcom202611"},
		"second.example": {Private: private},
		"empty.example":  nil,
	}}}
	raw, err := json.Marshal(&original)
	if err != nil {
		t.Fatal(err)
	}
	var restored SettingsCmd
	if err := json.Unmarshal(raw, &restored); err != nil {
		t.Fatal(err)
	}
	if restored.DKIM.Entries["first.example"].Selector != "edcom202611" {
		t.Fatal("generated decoder lost selector")
	}
	restored.DKIM.compile()
	for domain, selector := range map[string]string{"first.example": "edcom202611", "second.example": "old"} {
		signer := restored.DKIM.Entries[domain].dkimsign
		if signer == nil {
			t.Fatal("valid signing key lost")
		}
		header, err := signer.GetSigHeader([]byte("From: owned@" + domain + "\r\nTo: owned@fixture.invalid\r\nSubject: Selector test\r\n\r\nExact body.\r\n"))
		if err != nil {
			t.Fatal(err)
		}
		if !strings.Contains(header, "s="+selector+";") && !strings.Contains(header, "s="+selector+"\r") {
			t.Fatalf("wrong selector: %s", header)
		}
	}
	if original.DKIM.Selector != "old" {
		t.Fatal("default selector mutated")
	}
}

func TestRotationSelectorCannotInjectHeadersOrEscapeDNSLabels(t *testing.T) {
	for _, value := range []string{"bad\r\nX-Injected: true", "bad value", "bad/selector", ".empty", "empty..label", strings.Repeat("a", 64)} {
		if validRotationSelector(value) {
			t.Fatalf("invalid selector accepted: %q", value)
		}
	}
	for _, value := range []string{"edcom202611", "new.selector", "selector_name-2"} {
		if !validRotationSelector(value) {
			t.Fatal("valid selector rejected")
		}
	}
}
