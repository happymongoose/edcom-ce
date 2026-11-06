package sender

import (
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/pem"
	"os"
	"strings"
	"testing"
)

func TestRecipientSigningKeysAreDurableAndCannotSilentlyRotate(t *testing.T) {
	feedbackFixture(t)
	key := strings.Repeat("ab", 32)
	if err := storeRecipientKey("new-sink", key); err != nil {
		t.Fatal(err)
	}
	first := signedRecipientToken("send", "new-sink", "uid", key)
	if first != "v1.new-sink.uid.133ae0d9dd51f62e425faa2cf2c80ab513c275d210297c0c278dc49ccca8259a" {
		t.Fatalf("cross-language token contract changed: %s", first)
	}
	recipientKeysLock.Lock()
	recipientKeys = map[string]string{}
	recipientKeysLock.Unlock()
	if err := loadRecipientKeys(); err != nil || recipientSigningKey("new-sink") != key {
		t.Fatal("restart lost recipient signing key")
	}
	if err := storeRecipientKey("new-sink", strings.Repeat("cd", 32)); err == nil {
		t.Fatal("stable signing key silently rotated")
	}
	info, err := os.Stat(recipientKeyFile)
	if err != nil || info.Mode().Perm() != 0600 {
		t.Fatal("signing key storage is not private")
	}
	if signedRecipientToken("other-send", "new-sink", "uid", key) == first {
		t.Fatal("token not bound to send")
	}
}

func TestPKCS8RSAKeyIsUsableForDKIM(t *testing.T) {
	feedbackFixture(t)
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	encoded, err := x509.MarshalPKCS8PrivateKey(key)
	if err != nil {
		t.Fatal(err)
	}
	private := pem.EncodeToMemory(&pem.Block{Type: "PRIVATE KEY", Bytes: encoded})
	settings := DKIMSettings{Selector: "fixture", Entries: map[string]*DKIMEntry{"sender.fixture.invalid": {Private: string(private)}}}
	settings.compile()
	if settings.Entries["sender.fixture.invalid"].dkimsign == nil {
		t.Fatal("valid PKCS8 RSA key was rejected")
	}
	if _, err = settings.Entries["sender.fixture.invalid"].dkimsign.GetSigHeader([]byte("From: sender@sender.fixture.invalid\r\nTo: owned@example.invalid\r\nSubject: fixture\r\nList-Unsubscribe: <https://fixture.invalid/l>\r\nList-Unsubscribe-Post: List-Unsubscribe=One-Click\r\n\r\nFixture body\r\n")); err != nil {
		t.Fatal(err)
	}
}
