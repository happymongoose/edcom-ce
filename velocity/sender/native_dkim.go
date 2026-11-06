package sender

import (
	"bytes"
	"errors"
	authdkim "github.com/emersion/go-msgauth/dkim"
	"net/mail"
	"strings"
)

// Keep the message preparation interface small while using the maintained
// verifier's signer too. Malformed headers return errors instead of panicking.
type nativeDKIMSigner struct{ options *authdkim.SignOptions }

func (s *nativeDKIMSigner) GetSigHeader(raw []byte) (string, error) {
	message, err := mail.ReadMessage(bytes.NewReader(raw))
	if err != nil {
		return "", err
	}
	if len(message.Header["From"]) != 1 {
		return "", errors.New("DKIM requires one From header")
	}
	if _, err = mail.ParseAddress(message.Header.Get("From")); err != nil {
		return "", errors.New("DKIM From address invalid")
	}
	unsub, post := message.Header["List-Unsubscribe"], message.Header["List-Unsubscribe-Post"]
	if len(unsub) > 0 || len(post) > 0 {
		if len(unsub) != 1 || len(post) != 1 || strings.TrimSpace(post[0]) != "List-Unsubscribe=One-Click" {
			return "", errors.New("Unambiguous one-click headers required")
		}
	}
	signer, err := authdkim.NewSigner(s.options)
	if err != nil {
		return "", err
	}
	_, writeErr := signer.Write(raw)
	closeErr := signer.Close()
	if writeErr != nil {
		return "", writeErr
	}
	if closeErr != nil {
		return "", closeErr
	}
	return signer.Signature(), nil
}

func normaliseHeaderTemplate(raw string) string {
	return string(bytes.TrimRight([]byte(nlre.ReplaceAllLiteralString(raw, "\r\n")), "\r\n")) + "\r\n\r\n"
}
