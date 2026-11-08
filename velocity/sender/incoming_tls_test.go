package sender

import (
	"bytes"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"encoding/pem"
	"math/big"
	"net"
	"net/smtp"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/chrj/smtpd"
	"golang.org/x/sys/unix"
)

type smtpTLSFixture struct {
	bundle, cert, key []byte
	leaf              *x509.Certificate
}

func makeSMTPTLSFixture(t *testing.T, serial int64, before, after time.Time) smtpTLSFixture {
	t.Helper()
	key, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	template := &x509.Certificate{
		SerialNumber: big.NewInt(serial),
		Subject:      pkix.Name{CommonName: "owned SMTP fixture " + big.NewInt(serial).String()},
		DNSNames:     []string{"mta.fixture.test", "mta-alias.fixture.test"},
		NotBefore:    before, NotAfter: after, BasicConstraintsValid: true, IsCA: true,
		KeyUsage:    x509.KeyUsageDigitalSignature | x509.KeyUsageCertSign,
		ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
	}
	der, err := x509.CreateCertificate(rand.Reader, template, template, &key.PublicKey, key)
	if err != nil {
		t.Fatal(err)
	}
	private, err := x509.MarshalECPrivateKey(key)
	if err != nil {
		t.Fatal(err)
	}
	certificate := pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: der})
	keyPEM := pem.EncodeToMemory(&pem.Block{Type: "EC PRIVATE KEY", Bytes: private})
	leaf, err := x509.ParseCertificate(der)
	if err != nil {
		t.Fatal(err)
	}
	return smtpTLSFixture{append(append([]byte{}, certificate...), keyPEM...), certificate, keyPEM, leaf}
}

func writeSMTPTLSFixture(t *testing.T, path string, data []byte) {
	t.Helper()
	temporary := path + ".new"
	if err := os.WriteFile(temporary, data, 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.Rename(temporary, path); err != nil {
		t.Fatal(err)
	}
}

func TestIncomingSMTPTLSRejectsInvalidBundles(t *testing.T) {
	now := time.Now()
	valid := makeSMTPTLSFixture(t, 1, now.Add(-time.Hour), now.Add(time.Hour))
	other := makeSMTPTLSFixture(t, 2, now.Add(-time.Hour), now.Add(time.Hour))
	expired := makeSMTPTLSFixture(t, 3, now.Add(-2*time.Hour), now.Add(-time.Hour))
	future := makeSMTPTLSFixture(t, 4, now.Add(time.Hour), now.Add(2*time.Hour))
	cases := []struct {
		name string
		data []byte
	}{
		{"empty", nil}, {"malformed", []byte("private-material-canary")},
		{"mismatched_key", append(append([]byte{}, valid.cert...), other.key...)},
		{"expired", expired.bundle}, {"not_yet_valid", future.bundle},
		{"oversized", bytes.Repeat([]byte("x"), maxSMTPCertificateBundle+1)},
	}
	for _, item := range cases {
		t.Run(item.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "certificate.pem")
			writeSMTPTLSFixture(t, path, item.data)
			cfg, err := incomingSMTPTLS("mta.fixture.test", path)
			if err == nil || cfg != nil {
				t.Fatal("invalid bundle advertised STARTTLS")
			}
			if strings.Contains(err.Error(), "private-material-canary") {
				t.Fatal("private material leaked in error")
			}
		})
	}
	path := filepath.Join(t.TempDir(), "missing.pem")
	if cfg, err := incomingSMTPTLS("mta.fixture.test", path); err == nil || cfg != nil {
		t.Fatal("missing bundle accepted")
	}
	writeSMTPTLSFixture(t, path, valid.bundle)
	if cfg, err := incomingSMTPTLS("wrong.fixture.test", path); err == nil || cfg != nil {
		t.Fatal("wrong listener hostname accepted")
	}
	if err := os.Chmod(path, 0644); err != nil {
		t.Fatal(err)
	}
	if cfg, err := incomingSMTPTLS("mta.fixture.test", path); err == nil || cfg != nil {
		t.Fatal("publicly readable private key accepted")
	}
}

func TestIncomingSMTPTLSRejectsSymlinkAndFIFO(t *testing.T) {
	now := time.Now()
	valid := makeSMTPTLSFixture(t, 10, now.Add(-time.Hour), now.Add(time.Hour))
	dir := t.TempDir()
	target, link := filepath.Join(dir, "real.pem"), filepath.Join(dir, "link.pem")
	writeSMTPTLSFixture(t, target, valid.bundle)
	if err := os.Symlink(target, link); err != nil {
		t.Fatal(err)
	}
	if cfg, err := incomingSMTPTLS("mta.fixture.test", link); err == nil || cfg != nil {
		t.Fatal("symlink accepted")
	}
	fifo := filepath.Join(dir, "fifo.pem")
	if err := unix.Mkfifo(fifo, 0600); err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() { _, err := incomingSMTPTLS("mta.fixture.test", fifo); done <- err }()
	select {
	case err := <-done:
		if err == nil {
			t.Fatal("FIFO accepted")
		}
	case <-time.After(time.Second):
		t.Fatal("FIFO read blocked")
	}
}

func TestIncomingSMTPTLSAtomicReloadAndCachedExpiry(t *testing.T) {
	now := time.Now()
	first := makeSMTPTLSFixture(t, 11, now.Add(-time.Hour), now.Add(time.Hour))
	second := makeSMTPTLSFixture(t, 12, now.Add(-time.Hour), now.Add(time.Hour))
	size := len(first.bundle)
	if len(second.bundle) > size {
		size = len(second.bundle)
	}
	pad := func(data []byte) []byte {
		return append(append([]byte{}, data...), bytes.Repeat([]byte(" "), size-len(data))...)
	}
	path := filepath.Join(t.TempDir(), "server.pem")
	writeSMTPTLSFixture(t, path, pad(first.bundle))
	original, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	source := &smtpCertificateSource{path: path, hostname: "mta.fixture.test", now: func() time.Time { return now }}
	pair, err := source.certificate(nil)
	if err != nil || pair.Leaf.SerialNumber.Int64() != 11 {
		t.Fatal("initial certificate", err)
	}
	writeSMTPTLSFixture(t, path, pad(second.bundle))
	if err := os.Chtimes(path, original.ModTime(), original.ModTime()); err != nil {
		t.Fatal(err)
	}
	replacement, _ := os.Stat(path)
	if replacement.Size() != original.Size() || !replacement.ModTime().Equal(original.ModTime()) {
		t.Fatal("fixture metadata must match")
	}
	pair, err = source.certificate(nil)
	if err != nil || pair.Leaf.SerialNumber.Int64() != 12 {
		t.Fatal("atomic renewal was not reloaded", err)
	}
	if _, err = source.certificate(&tls.ClientHelloInfo{ServerName: "mta-alias.fixture.test"}); err != nil {
		t.Fatal(err)
	}
	if _, err = source.certificate(&tls.ClientHelloInfo{ServerName: "not-ours.fixture.test"}); err == nil {
		t.Fatal("uncovered SNI accepted")
	}
	source.now = func() time.Time { return now.Add(2 * time.Hour) }
	if _, err = source.certificate(nil); err == nil {
		t.Fatal("expired cached certificate accepted")
	}
	source.now = func() time.Time { return now }
	writeSMTPTLSFixture(t, path, []byte("private-material-canary"))
	if _, err = source.certificate(nil); err == nil {
		t.Fatal("invalid replacement silently reused old key")
	}
	writeSMTPTLSFixture(t, path, first.bundle)
	if _, err = source.certificate(nil); err != nil {
		t.Fatal("valid bundle did not recover", err)
	}
}

func TestIncomingSMTPTLSRealSMTPAndRenewalWithoutRestart(t *testing.T) {
	now := time.Now()
	first := makeSMTPTLSFixture(t, 21, now.Add(-time.Hour), now.Add(time.Hour))
	second := makeSMTPTLSFixture(t, 22, now.Add(-time.Hour), now.Add(time.Hour))
	path := filepath.Join(t.TempDir(), "server.pem")
	writeSMTPTLSFixture(t, path, first.bundle)
	cfg, err := incomingSMTPTLS("mta.fixture.test", path)
	if err != nil {
		t.Fatal(err)
	}
	if cfg.MinVersion != tls.VersionTLS12 {
		t.Fatal("TLS minimum was not enforced")
	}
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	received := make(chan smtpd.Peer, 2)
	server := &smtpd.Server{Hostname: "mta.fixture.test", TLSConfig: cfg, ReadTimeout: 5 * time.Second, WriteTimeout: 5 * time.Second,
		Handler: func(peer smtpd.Peer, _ smtpd.Envelope) error { received <- peer; return nil }}
	stopped := make(chan error, 1)
	go func() { stopped <- server.Serve(listener) }()
	t.Cleanup(func() {
		server.Shutdown(false)
		select {
		case <-stopped:
		case <-time.After(3 * time.Second):
			t.Error("SMTP server did not stop")
		}
	})
	roots := x509.NewCertPool()
	roots.AppendCertsFromPEM(first.cert)
	roots.AppendCertsFromPEM(second.cert)
	connect := func(version uint16) *smtp.Client {
		conn, err := net.DialTimeout("tcp", listener.Addr().String(), time.Second)
		if err != nil {
			t.Fatal(err)
		}
		conn.SetDeadline(time.Now().Add(5 * time.Second))
		client, err := smtp.NewClient(conn, "mta.fixture.test")
		if err != nil {
			conn.Close()
			t.Fatal(err)
		}
		if ok, _ := client.Extension("STARTTLS"); !ok {
			client.Close()
			t.Fatal("STARTTLS not advertised")
		}
		if ok, _ := client.Extension("AUTH"); ok {
			client.Close()
			t.Fatal("TLS change must not add authentication")
		}
		err = client.StartTLS(&tls.Config{RootCAs: roots, ServerName: "mta.fixture.test", MinVersion: version, MaxVersion: version})
		if err != nil {
			client.Close()
			t.Fatal(err)
		}
		return client
	}
	for i, version := range []uint16{tls.VersionTLS12, tls.VersionTLS13} {
		if i == 1 {
			writeSMTPTLSFixture(t, path, second.bundle)
		}
		client := connect(version)
		state, ok := client.TLSConnectionState()
		if !ok || state.Version != version || state.PeerCertificates[0].SerialNumber.Int64() != int64(21+i) {
			client.Close()
			t.Fatal("wrong served certificate/version")
		}
		if ok, _ := client.Extension("AUTH"); ok {
			client.Close()
			t.Fatal("unexpected SMTP AUTH")
		}
		if err := client.Mail("sender@fixture.invalid"); err != nil {
			t.Fatal(err)
		}
		if err := client.Rcpt("recipient@fixture.invalid"); err != nil {
			t.Fatal(err)
		}
		writer, err := client.Data()
		if err != nil {
			t.Fatal(err)
		}
		if _, err = writer.Write([]byte("Subject: owned TLS fixture\r\n\r\nOwned fixture\r\n")); err != nil {
			t.Fatal(err)
		}
		if err = writer.Close(); err != nil {
			t.Fatal(err)
		}
		if err = client.Quit(); err != nil {
			t.Fatal(err)
		}
		select {
		case peer := <-received:
			if peer.TLS == nil || peer.TLS.Version != version {
				t.Fatal("handler did not observe TLS")
			}
		case <-time.After(time.Second):
			t.Fatal("fixture message not handed off")
		}
	}
	conn, err := net.DialTimeout("tcp", listener.Addr().String(), time.Second)
	if err != nil {
		t.Fatal(err)
	}
	conn.SetDeadline(time.Now().Add(3 * time.Second))
	old, err := smtp.NewClient(conn, "mta.fixture.test")
	if err != nil {
		conn.Close()
		t.Fatal(err)
	}
	if err = old.StartTLS(&tls.Config{RootCAs: roots, ServerName: "mta.fixture.test", MinVersion: tls.VersionTLS10, MaxVersion: tls.VersionTLS11}); err == nil {
		old.Close()
		t.Fatal("obsolete TLS negotiated")
	}
	old.Close()
}

func TestIncomingSMTPIdentityAtColdStart(t *testing.T) {
	now := time.Now()
	valid := makeSMTPTLSFixture(t, 301, now.Add(-time.Hour), now.Add(time.Hour))
	path := filepath.Join(t.TempDir(), "certificate.pem")
	writeSMTPTLSFixture(t, path, valid.bundle)
	tests := []struct {
		name, explicit string
		hosts          []string
		want           string
		enabled        bool
	}{
		{"configured_receiving_name", "", []string{"uncovered.fixture.test", "mta.fixture.test"}, "mta.fixture.test", true},
		{"explicit_name", "mta-alias.fixture.test", []string{"mta.fixture.test"}, "mta-alias.fixture.test", true},
		{"explicit_mismatch_fails_closed", "foreign.fixture.test", []string{"mta.fixture.test"}, "foreign.fixture.test", false},
		{"no_covered_name", "", []string{"foreign.fixture.test"}, "localhost.localdomain", false},
		{"no_names", "", nil, "localhost.localdomain", false},
	}
	for _, item := range tests {
		t.Run(item.name, func(t *testing.T) {
			domain, cfg, err := incomingSMTPIdentity(item.explicit, item.hosts, path)
			if domain != item.want || (cfg != nil) != item.enabled || (err == nil) != item.enabled {
				t.Fatalf("unexpected identity/TLS: %s %v %v", domain, cfg != nil, err)
			}
		})
	}
}
