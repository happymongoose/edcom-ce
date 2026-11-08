package sender

import (
	"crypto/tls"
	"crypto/x509"
	"errors"
	"fmt"
	"io"
	"os"
	"sync"
	"time"

	"golang.org/x/sys/unix"
)

const incomingSMTPCertificateBundle = "/conf/smtp-certificate.pem"
const maxSMTPCertificateBundle = 1024 * 1024

// A single private PEM bundle makes certificate/key renewal atomic. Read it
// again after an inode/metadata change, so renewal never restarts the sender.
type smtpCertificateSource struct {
	path     string
	hostname string
	mu       sync.Mutex
	info     os.FileInfo
	pair     *tls.Certificate
	now      func() time.Time
}

func (s *smtpCertificateSource) certificate(hello *tls.ClientHelloInfo) (*tls.Certificate, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	fd, err := unix.Open(s.path, unix.O_RDONLY|unix.O_CLOEXEC|unix.O_NOFOLLOW|unix.O_NONBLOCK, 0)
	if err != nil {
		return nil, fmt.Errorf("open SMTP certificate bundle: %w", err)
	}
	file := os.NewFile(uintptr(fd), s.path)
	defer file.Close()
	info, err := file.Stat()
	if err != nil {
		return nil, err
	}
	if !info.Mode().IsRegular() || info.Mode().Perm()&0077 != 0 || info.Size() <= 0 || info.Size() > maxSMTPCertificateBundle {
		return nil, errors.New("SMTP certificate bundle must be a bounded private regular file")
	}
	if s.pair == nil || s.info == nil || !os.SameFile(s.info, info) || s.info.Size() != info.Size() || !s.info.ModTime().Equal(info.ModTime()) {
		data, readErr := io.ReadAll(io.LimitReader(file, maxSMTPCertificateBundle+1))
		if readErr != nil {
			return nil, readErr
		}
		if len(data) > maxSMTPCertificateBundle {
			return nil, errors.New("SMTP certificate bundle is too large")
		}
		after, statErr := file.Stat()
		if statErr != nil || after.Size() != info.Size() || !after.ModTime().Equal(info.ModTime()) {
			return nil, errors.New("SMTP certificate bundle changed while reading")
		}
		pair, parseErr := tls.X509KeyPair(data, data)
		if parseErr != nil {
			return nil, errors.New("SMTP certificate bundle is not a matching certificate and key")
		}
		if len(pair.Certificate) == 0 {
			return nil, errors.New("SMTP certificate chain is empty")
		}
		leaf, parseErr := x509.ParseCertificate(pair.Certificate[0])
		if parseErr != nil {
			return nil, errors.New("SMTP certificate leaf is invalid")
		}
		pair.Leaf = leaf
		s.pair, s.info = &pair, info
	}
	now := s.now()
	if now.Before(s.pair.Leaf.NotBefore) || !now.Before(s.pair.Leaf.NotAfter) {
		return nil, errors.New("SMTP certificate is not currently valid")
	}
	if err := s.pair.Leaf.VerifyHostname(s.hostname); err != nil {
		return nil, errors.New("SMTP certificate does not cover the listener hostname")
	}
	if hello != nil && hello.ServerName != "" {
		if err := s.pair.Leaf.VerifyHostname(hello.ServerName); err != nil {
			return nil, errors.New("SMTP certificate does not cover the requested server name")
		}
	}
	return s.pair, nil
}

func incomingSMTPTLS(hostname, path string) (*tls.Config, error) {
	source := &smtpCertificateSource{path: path, hostname: hostname, now: time.Now}
	if _, err := source.certificate(nil); err != nil {
		return nil, err
	}
	return &tls.Config{
		MinVersion:     tls.VersionTLS12,
		GetCertificate: source.certificate,
	}, nil
}

// The legacy IP file stores addresses without hostnames. At cold start, use a
// configured receiving hostname covered by the certificate; no settings POST
// or outbound EHLO change is needed. An explicit listener name stays binding.
func incomingSMTPIdentity(domain string, receivingHosts []string, path string) (string, *tls.Config, error) {
	if domain != "" {
		cfg, err := incomingSMTPTLS(domain, path)
		return domain, cfg, err
	}
	for _, hostname := range receivingHosts {
		if hostname == "" {
			continue
		}
		if cfg, err := incomingSMTPTLS(hostname, path); err == nil {
			return hostname, cfg, nil
		}
	}
	domain = "localhost.localdomain"
	cfg, err := incomingSMTPTLS(domain, path)
	return domain, cfg, err
}
