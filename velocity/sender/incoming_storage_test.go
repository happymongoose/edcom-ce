package sender

import (
	"github.com/chrj/smtpd"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func incomingFixture(t *testing.T) {
	t.Helper()
	feedbackFixture(t)
	oldRoot := incomingRoot
	oldAllowed := allowedMailDomains
	incomingRoot = t.TempDir()
	config.MailUID = os.Getuid()
	config.MailGID = os.Getgid()
	allowedMailDomains = map[string]bool{"sender.invalid": true}
	t.Cleanup(func() { incomingRoot = oldRoot; allowedMailDomains = oldAllowed })
}
func TestIncomingSMTPAcceptanceRequiresDurableSpool(t *testing.T) {
	incomingFixture(t)
	raw := []byte("From: source@example.invalid\r\nTo: abuse@sender.invalid\r\nContent-Type: text/plain\r\n\r\nSynthetic retained body\r\n")
	env := smtpd.Envelope{Sender: "source@example.invalid", Recipients: []string{"abuse@sender.invalid"}, Data: raw}
	if err := mailHandler(smtpd.Peer{HeloName: "fixture"}, env); err != nil {
		t.Fatal(err)
	}
	files, err := os.ReadDir(filepath.Join(incomingRoot, "new"))
	if err != nil || len(files) != 1 {
		t.Fatal("accepted incoming message not retained")
	}
	path := filepath.Join(incomingRoot, "new", files[0].Name())
	saved, err := os.ReadFile(path)
	if err != nil || !strings.HasSuffix(string(saved), string(raw)) {
		t.Fatal("incoming content changed or missing")
	}
	info, _ := os.Stat(path)
	if info.Mode().Perm() != 0600 {
		t.Fatal("incoming message is not private")
	}
	pending, _ := os.ReadDir(filepath.Join(incomingRoot, "tmp"))
	if len(pending) != 0 {
		t.Fatal("temporary message survived successful commit")
	}
}
func TestIncomingStorageFailureReturns451InsteadOfSuccess(t *testing.T) {
	incomingFixture(t)
	incomingRoot = filepath.Join(t.TempDir(), "not-a-directory")
	if err := os.WriteFile(incomingRoot, []byte("fault"), 0600); err != nil {
		t.Fatal(err)
	}
	err := mailHandler(smtpd.Peer{}, smtpd.Envelope{Recipients: []string{"abuse@sender.invalid"}, Data: []byte("Content-Type: text/plain\r\n\r\nfixture")})
	reply, ok := err.(*smtpd.Error)
	if !ok || reply.Code != 451 {
		t.Fatalf("storage failure incorrectly accepted: %v", err)
	}
}
