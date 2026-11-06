package sender

import (
	"context"
	"crypto/rand"
	"crypto/rsa"
	"crypto/x509"
	"encoding/base64"
	"encoding/binary"
	"encoding/json"
	"encoding/pem"
	"io"
	"log"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	dkim "github.com/fastingsamurai/go-dkim"
)

func feedbackFixture(t *testing.T) {
	t.Helper()
	oldRoot, oldClient, oldSender, oldConfig := feedbackRoot, feedbackClient, mainSender, config
	oldKeys, oldKeyFile := recipientKeys, recipientKeyFile
	recipientKeys = map[string]string{"fixture-sink": strings.Repeat("11", 32)}
	recipientKeyFile = filepath.Join(t.TempDir(), "recipient-token-keys.json")
	t.Cleanup(func() { recipientKeys = oldKeys; recipientKeyFile = oldKeyFile })
	oldTrace := trace
	trace = log.New(io.Discard, "", 0)
	t.Cleanup(func() { trace = oldTrace })
	feedbackRoot = t.TempDir()
	feedbackClient = &http.Client{Timeout: time.Second, CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }}
	mainSender = &Sender{SinkID: "fixture-sink"}
	config.AccessKey = "fixture-secret"
	if err := feedbackDirs(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { feedbackRoot = oldRoot; feedbackClient = oldClient; mainSender = oldSender; config = oldConfig })
}

func recordCount(t *testing.T, part string) int {
	t.Helper()
	paths, err := feedbackFiles(part)
	if err != nil {
		t.Fatal(err)
	}
	return len(paths)
}

func addFixtureEvent(t *testing.T, id string) {
	t.Helper()
	if err := persistFeedback(id, Event{Type: "complaint", CampID: "fixture-send", Email: "owned@example.invalid"}); err != nil {
		t.Fatal(err)
	}
}

func TestFeedbackFailureRetainsStableBatch(t *testing.T) {
	feedbackFixture(t)
	id := strings.Repeat("a", 32)
	addFixtureEvent(t, id)
	calls := 0
	firstID := ""
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var message EventMsg
		if err := json.NewDecoder(r.Body).Decode(&message); err != nil {
			t.Error(err)
		}
		if message.AccessKey != "fixture-secret" {
			t.Error("missing current credential")
		}
		calls++
		if calls == 1 {
			firstID = message.BatchID
			w.WriteHeader(500)
			return
		}
		if message.BatchID != firstID {
			t.Error("retry changed identity")
		}
		json.NewEncoder(w).Encode(feedbackReceipt{Format: 1, BatchID: message.BatchID, Owned: true, Status: "applied"})
	}))
	defer server.Close()
	config.UpstreamURL = server.URL
	if _, err := flushFeedback(); err == nil {
		t.Fatal("500 accepted")
	}
	if recordCount(t, "records") != 1 || recordCount(t, "batches") != 1 {
		t.Fatal("lost durable ownership")
	}
	for _, part := range []string{"records", "batches"} {
		paths, _ := feedbackFiles(part)
		for _, path := range paths {
			raw, _ := os.ReadFile(path)
			if strings.Contains(string(raw), "fixture-secret") {
				t.Fatal("credential stored in spool")
			}
		}
	}
	if ok, err := flushFeedback(); !ok || err != nil {
		t.Fatalf("recovery failed: %v", err)
	}
	if recordCount(t, "records") != 0 || recordCount(t, "batches") != 0 {
		t.Fatal("acknowledged records remain")
	}
}

func TestFeedbackInvalidReceiptsRetainRecords(t *testing.T) {
	for _, kind := range []string{"empty", "mismatch", "not-owned", "bad-status", "old-server", "redirect", "malformed"} {
		t.Run(kind, func(t *testing.T) {
			feedbackFixture(t)
			addFixtureEvent(t, strings.Repeat("b", 32))
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var message EventMsg
				json.NewDecoder(r.Body).Decode(&message)
				receipt := feedbackReceipt{Format: 1, BatchID: message.BatchID, Owned: true, Status: "applied"}
				switch kind {
				case "empty":
					return
				case "mismatch":
					receipt.BatchID = "other"
				case "not-owned":
					receipt.Owned = false
				case "bad-status":
					receipt.Status = "unknown"
				case "old-server":
					io.WriteString(w, "{}")
					return
				case "redirect":
					w.Header().Set("Location", "http://public.invalid/")
					w.WriteHeader(302)
					return
				case "malformed":
					io.WriteString(w, "{")
					return
				}
				json.NewEncoder(w).Encode(receipt)
			}))
			defer server.Close()
			config.UpstreamURL = server.URL
			if _, err := flushFeedback(); err == nil {
				t.Fatal("invalid receipt accepted")
			}
			if recordCount(t, "records") != 1 {
				t.Fatal("record lost")
			}
		})
	}
}

func TestFeedbackHeldReceiptTransfersOwnership(t *testing.T) {
	feedbackFixture(t)
	addFixtureEvent(t, strings.Repeat("c", 32))
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var message EventMsg
		json.NewDecoder(r.Body).Decode(&message)
		w.WriteHeader(202)
		json.NewEncoder(w).Encode(feedbackReceipt{Format: 1, BatchID: message.BatchID, Owned: true, Status: "held"})
	}))
	defer server.Close()
	config.UpstreamURL = server.URL
	if ok, err := flushFeedback(); !ok || err != nil {
		t.Fatal(err)
	}
	if recordCount(t, "records") != 0 {
		t.Fatal("durably owned held record incorrectly retried")
	}
}

func TestFeedbackManifestSurvivesRestartBoundary(t *testing.T) {
	feedbackFixture(t)
	addFixtureEvent(t, strings.Repeat("d", 32))
	first, path, err := nextFeedbackBatch()
	if err != nil {
		t.Fatal(err)
	}
	second, other, err := nextFeedbackBatch()
	if err != nil {
		t.Fatal(err)
	}
	if first.ID != second.ID || path != other {
		t.Fatal("recovered manifest identity changed")
	}
	// Simulate interrupted cleanup: source record removed, manifest retained.
	os.Remove(filepath.Join(feedbackRoot, "records", strings.Repeat("d", 32)+".json"))
	third, _, err := nextFeedbackBatch()
	if err != nil || third.ID != first.ID || len(third.Events) != 1 {
		t.Fatal("manifest lost owned payload")
	}
}

func TestFeedbackCorruptRecordHeldAndGoodRecordProgresses(t *testing.T) {
	feedbackFixture(t)
	os.WriteFile(filepath.Join(feedbackRoot, "records", "bad.json"), []byte("{"), 0600)
	addFixtureEvent(t, strings.Repeat("e", 32))
	batch, _, err := nextFeedbackBatch()
	if err != nil || batch == nil || len(batch.Events) != 1 {
		t.Fatal("valid record starved")
	}
	if recordCount(t, "held") != 1 {
		t.Fatal("corrupt evidence not retained")
	}
}

func TestUnsubscribeScannerMethodsDoNotApplyOrQueue(t *testing.T) {
	feedbackFixture(t)
	calls := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { calls++ }))
	defer server.Close()
	config.UpstreamURL = server.URL
	for _, method := range []string{"GET", "HEAD", "DELETE", "PUT", "OPTIONS"} {
		request := httptest.NewRequest(method, "http://tracking.invalid/l", nil)
		result := httptest.NewRecorder()
		handleUnsubscribe(result, request, url.Values{"t": {"unsub"}, "c": {"fixture"}, "u": {"fixture"}})
		if result.Header().Get("X-EDCOM-Unsubscribe-Applied") != "" {
			t.Fatal("false persistence receipt")
		}
		if method == "GET" && !strings.Contains(result.Body.String(), "<form") {
			t.Fatal("missing browser confirmation")
		}
		if method == "HEAD" && result.Body.Len() != 0 {
			t.Fatal("HEAD body present")
		}
	}
	if calls != 0 || recordCount(t, "records") != 0 {
		t.Fatal("scanner caused side effect")
	}
}

func TestUnsubscribeRequiresAuthoritativeReceipt(t *testing.T) {
	for _, mode := range []string{"applied", "unavailable", "old-server", "redirect", "bad-token", "pending", "held"} {
		t.Run(mode, func(t *testing.T) {
			feedbackFixture(t)
			calls := 0
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				calls++
				var message EventMsg
				json.NewDecoder(r.Body).Decode(&message)
				if r.Method != "POST" || len(message.Events) != 1 || message.Events[0].CampID != "fixture" || r.URL.Path != "/api/events/fixture-sink" {
					t.Error("forwarded wrong request")
				}
				switch mode {
				case "applied":
					json.NewEncoder(w).Encode(feedbackReceipt{Format: 1, BatchID: message.BatchID, Owned: true, Status: "applied"})
				case "pending", "held":
					w.WriteHeader(202)
					json.NewEncoder(w).Encode(feedbackReceipt{Format: 1, BatchID: message.BatchID, Owned: true, Status: mode})
				case "unavailable":
					w.WriteHeader(503)
				case "redirect":
					w.Header().Set("Location", "http://public.invalid/")
					w.WriteHeader(302)
				case "bad-token":
					w.WriteHeader(400)
				}
			}))
			defer server.Close()
			config.UpstreamURL = server.URL
			request := httptest.NewRequest("POST", "http://tracking.invalid/l", strings.NewReader("List-Unsubscribe=One-Click"))
			request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
			result := httptest.NewRecorder()
			handleUnsubscribe(result, request, url.Values{"t": {"unsub"}, "c": {"fixture"}, "u": {"fixture"}})
			if mode == "applied" {
				if result.Code != 200 || result.Header().Get("X-EDCOM-Unsubscribe-Applied") != "1" {
					t.Fatal("valid receipt not accepted")
				}
			} else if result.Code == 200 {
				t.Fatal("false success without persistence receipt")
			}
			if calls != 1 {
				t.Fatal("redirect/retry unexpectedly followed")
			}
		})
	}
}

func TestDKIMCryptographicallyCoversBothUnsubscribeHeaders(t *testing.T) {
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	private := pem.EncodeToMemory(&pem.Block{Type: "RSA PRIVATE KEY", Bytes: x509.MarshalPKCS1PrivateKey(key)})
	settings := DKIMSettings{Selector: "fixture", Entries: map[string]*DKIMEntry{"example.invalid": {Private: string(private)}}}
	settings.compile()
	signer := settings.Entries["example.invalid"].dkimsign
	if signer == nil {
		t.Fatal("fixture key did not compile")
	}
	message := []byte("From: owned@example.invalid\r\nTo: recipient@example.invalid\r\nSubject: Fixture\r\nDate: Fri, 6 Nov 2026 12:00:00 +0000\r\nMessage-ID: <fixture@example.invalid>\r\nMIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: 7bit\r\nList-Unsubscribe: <https://tracking.invalid/l?fixture>\r\nList-Unsubscribe-Post: List-Unsubscribe=One-Click\r\n\r\nSynthetic test body.\r\n")
	signature, err := signer.GetSigHeader(message)
	if err != nil {
		t.Fatal(err)
	}
	public, _ := x509.MarshalPKIXPublicKey(&key.PublicKey)
	txt := "v=DKIM1; k=rsa; p=" + base64.StdEncoding.EncodeToString(public)
	socket, err := net.ListenPacket("udp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer socket.Close()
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
	oldResolver := net.DefaultResolver
	net.DefaultResolver = &net.Resolver{PreferGo: true, Dial: func(ctx context.Context, network, address string) (net.Conn, error) {
		return net.Dial("udp", socket.LocalAddr().String())
	}}
	defer func() { net.DefaultResolver = oldResolver }()
	signed := append([]byte(signature), message...)
	if status, err := dkim.Verify(signed); err != nil || status != dkim.SUCCESS {
		t.Fatalf("generated signature invalid: %v %v", status, err)
	}
	for _, change := range [][2]string{
		{"List-Unsubscribe: <https://tracking.invalid/l?fixture>", "List-Unsubscribe: <https://tracking.invalid/l?tampered>"},
		{"List-Unsubscribe-Post: List-Unsubscribe=One-Click", "List-Unsubscribe-Post: invalid"},
	} {
		changed := []byte(strings.Replace(string(signed), change[0], change[1], 1))
		if status, _ := dkim.Verify(changed); status == dkim.SUCCESS {
			t.Fatal("tampered unsubscribe header still verifies")
		}
	}
}

func TestUnsubscribeRejectsDuplicateConfirmationAndWrongMediaType(t *testing.T) {
	feedbackFixture(t)
	for _, test := range []struct{ body, media string }{
		{"confirm=1&confirm=0", "application/x-www-form-urlencoded"},
		{"List-Unsubscribe=One-Click&List-Unsubscribe=Other", "application/x-www-form-urlencoded"},
		{"confirm=1", "application/x-www-form-urlencoded-evil"},
	} {
		request := httptest.NewRequest("POST", "http://tracking.invalid/l", strings.NewReader(test.body))
		request.Header.Set("Content-Type", test.media)
		result := httptest.NewRecorder()
		handleUnsubscribe(result, request, url.Values{"t": {"unsub"}, "c": {"fixture"}, "u": {"fixture"}})
		if result.Code < 400 || result.Header().Get("X-EDCOM-Unsubscribe-Applied") != "" || recordCount(t, "records") != 0 {
			t.Fatal("ambiguous request was accepted")
		}
	}
}
