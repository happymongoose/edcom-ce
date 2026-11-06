package sender

import (
	"bytes"
	"fmt"
	"github.com/chrj/smtpd"
	"os"
	"path/filepath"
	"strings"
	"sync"
)

var allowedMailDomains map[string]bool = make(map[string]bool)

var allowedLock sync.Mutex

func mailHandler(peer smtpd.Peer, env smtpd.Envelope) error {
	defer handlePanic()

	trace.Printf(":MAIL:::Incoming mail received")

	allowedLock.Lock()

	for _, rcpt := range env.Recipients {
		trimmed := strings.TrimSpace(rcpt)
		ind := strings.IndexRune(trimmed, '@')
		if ind < 0 || !allowedMailDomains[trimmed[ind+1:]] {
			trace.Println(":MAIL:::Mail rejected, invalid recipient domain")
			allowedLock.Unlock()
			return &smtpd.Error{Code: 551, Message: "Invalid recipient domain"}
		}
	}

	allowedLock.Unlock()

	if err := checkComplaint(env.Data); err != nil {
		return &smtpd.Error{Code: 451, Message: "Feedback storage temporarily unavailable"}
	}

	if err := storeIncomingMail(peer, env); err != nil {
		trace.Println(":MAIL:::Incoming storage failed; SMTP acceptance withheld")
		return &smtpd.Error{Code: 451, Message: "Incoming storage temporarily unavailable"}
	}
	return nil
}

var incomingRoot = "/mail"

func incomingDirectories() error {
	for _, part := range []string{"tmp", "cur", "new"} {
		dir := filepath.Join(incomingRoot, part)
		if err := os.MkdirAll(dir, 0750); err != nil {
			return err
		}
		if err := os.Chown(dir, config.MailUID, config.MailGID); err != nil {
			return err
		}
	}
	return syncDirectory(incomingRoot)
}

func storeIncomingMail(peer smtpd.Peer, env smtpd.Envelope) error {
	if err := incomingDirectories(); err != nil {
		return err
	}
	file, err := os.CreateTemp(filepath.Join(incomingRoot, "tmp"), "incoming-")
	if err != nil {
		return err
	}
	name := file.Name()
	defer os.Remove(name)
	defer file.Close()
	var headers bytes.Buffer
	fmt.Fprintf(&headers, "X-Peer-HeloName: %s\r\nX-Peer-Addr: %v\r\nX-From: %s\r\n", peer.HeloName, peer.Addr, env.Sender)
	for _, recipient := range env.Recipients {
		fmt.Fprintf(&headers, "X-Rcpt: %s\r\n", recipient)
	}
	if _, err = file.Write(headers.Bytes()); err != nil {
		return err
	}
	if _, err = file.Write(env.Data); err != nil {
		return err
	}
	if err = file.Chown(config.MailUID, config.MailGID); err != nil {
		return err
	}
	if err = file.Sync(); err != nil {
		return err
	}
	if err = file.Close(); err != nil {
		return err
	}
	if err = os.Rename(name, filepath.Join(incomingRoot, "new", filepath.Base(name))); err != nil {
		return err
	}
	if err = syncDirectory(filepath.Join(incomingRoot, "new")); err != nil {
		return err
	}
	return syncDirectory(filepath.Join(incomingRoot, "tmp"))
}
