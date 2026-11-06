package sender

import (
	"encoding/json"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

func TestFeedbackCrashHelper(t *testing.T) {
	if os.Getenv("EDCOM_FEEDBACK_CRASH_HELPER") != "1" {
		return
	}
	feedbackRoot = os.Getenv("EDCOM_FEEDBACK_ROOT")
	trace = log.New(io.Discard, "", 0)
	config.UpstreamURL = os.Getenv("EDCOM_FEEDBACK_URL")
	config.AccessKey = "fixture-secret"
	mainSender = &Sender{SinkID: "fixture-sink"}
	if err := persistFeedback(strings.Repeat("a", 32), Event{Type: "complaint", CampID: "fixture-send", Email: "owned@example.invalid"}); err != nil {
		t.Fatal(err)
	}
	if _, err := flushFeedback(); err != nil {
		t.Fatal(err)
	}
}

func TestFeedbackSIGKILLAfterReceiverCommitBeforeAcknowledgement(t *testing.T) {
	feedbackFixture(t)
	var mu sync.Mutex
	seen := map[string]bool{}
	applied, requests := 0, 0
	accepted := make(chan string, 1)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var message EventMsg
		if err := json.NewDecoder(r.Body).Decode(&message); err != nil {
			t.Error(err)
			return
		}
		mu.Lock()
		requests++
		first := requests == 1
		if !seen[message.BatchID] {
			seen[message.BatchID] = true
			applied++
		}
		mu.Unlock()
		if first {
			accepted <- message.BatchID
			<-r.Context().Done()
			return
		}
		json.NewEncoder(w).Encode(feedbackReceipt{Format: 1, BatchID: message.BatchID, Owned: true, Status: "applied"})
	}))
	defer server.Close()
	config.UpstreamURL = server.URL
	binary, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	process := exec.Command(binary, "-test.run=^TestFeedbackCrashHelper$", "-test.timeout=15s")
	process.Env = append(os.Environ(), "EDCOM_FEEDBACK_CRASH_HELPER=1", "EDCOM_FEEDBACK_ROOT="+feedbackRoot, "EDCOM_FEEDBACK_URL="+server.URL)
	if err = process.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if process.ProcessState == nil {
			process.Process.Kill()
			process.Wait()
		}
	})
	var originalID string
	select {
	case originalID = <-accepted:
	case <-time.After(8 * time.Second):
		t.Fatal("child never reached receiver acceptance")
	}
	if err = process.Process.Kill(); err != nil {
		t.Fatal(err)
	}
	if err = process.Wait(); err == nil {
		t.Fatal("child was not actually killed")
	}
	if recordCount(t, "records") != 1 || recordCount(t, "batches") != 1 {
		t.Fatal("SIGKILL lost durable source/manifest")
	}
	batch, _, err := nextFeedbackBatch()
	if err != nil || batch == nil || batch.ID != originalID {
		t.Fatal("restart changed transferred identity")
	}
	if progressed, err := flushFeedback(); !progressed || err != nil {
		t.Fatalf("restart failed: %v", err)
	}
	mu.Lock()
	effects, calls := applied, requests
	mu.Unlock()
	if effects != 1 || calls != 2 {
		t.Fatalf("lost ACK repeated effects: effects=%d requests=%d", effects, calls)
	}
	if recordCount(t, "records") != 0 || recordCount(t, "batches") != 0 {
		t.Fatal("valid repeated receipt did not clear owned copies")
	}
}

func TestFeedbackStorageFailureBlocksProducerUntilRecovery(t *testing.T) {
	feedbackFixture(t)
	feedbackRoot = filepath.Join(t.TempDir(), "outbox")
	if err := os.WriteFile(feedbackRoot, []byte("storage fault fixture"), 0600); err != nil {
		t.Fatal(err)
	}
	done := make(chan struct{})
	go func() { queueEvent(Event{Type: "complaint", CampID: "fixture-send"}); close(done) }()
	select {
	case <-done:
		t.Fatal("producer acknowledged failed storage")
	case <-time.After(100 * time.Millisecond):
	}
	if err := os.Rename(feedbackRoot, feedbackRoot+".fault"); err != nil {
		t.Fatal(err)
	}
	select {
	case <-done:
	case <-time.After(4 * time.Second):
		t.Fatal("producer did not recover")
	}
	if recordCount(t, "records") != 1 {
		t.Fatal("recovered producer lost event")
	}
}

func TestFeedbackValidJSONCorruptionIsQuarantined(t *testing.T) {
	feedbackFixture(t)
	id := strings.Repeat("a", 32)
	addFixtureEvent(t, id)
	path := filepath.Join(feedbackRoot, "records", id+".json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	raw = []byte(strings.Replace(string(raw), "owned@example.invalid", "other@example.invalid", 1))
	if err = os.WriteFile(path, raw, 0600); err != nil {
		t.Fatal(err)
	}
	batch, _, err := nextFeedbackBatch()
	if err != nil || batch != nil || recordCount(t, "held") != 1 {
		t.Fatalf("content corruption not held: %v", err)
	}
}

func TestFeedbackOldestRecordCannotStarveBehindRandomIDs(t *testing.T) {
	feedbackFixture(t)
	old := strings.Repeat("f", 32)
	newer := strings.Repeat("a", 32)
	addFixtureEvent(t, old)
	addFixtureEvent(t, newer)
	tm := time.Now().Add(-time.Hour)
	if err := os.Chtimes(filepath.Join(feedbackRoot, "records", old+".json"), tm, tm); err != nil {
		t.Fatal(err)
	}
	batch, _, err := nextFeedbackBatch()
	if err != nil || len(batch.Records) != 2 || batch.Records[0] != old {
		t.Fatal("random ID sorting starved older feedback")
	}
}
