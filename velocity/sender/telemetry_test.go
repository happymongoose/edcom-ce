package sender

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestTelemetryRejectsUnauthorisedRequestsBeforeCollection(t *testing.T) {
	oldConfig, oldTrace := config, trace
	config.AccessKey = "owned-telemetry-test-key"
	trace = log.New(io.Discard, "", 0)
	t.Cleanup(func() { config = oldConfig; trace = oldTrace })
	telemetryMu.Lock()
	defer telemetryMu.Unlock()
	for _, key := range []string{"", "wrong-key"} {
		req := httptest.NewRequest(http.MethodGet, "http://management.invalid/telemetry", nil)
		if key != "" {
			req.Header.Set("Authorization", "Bearer "+key)
		}
		out := httptest.NewRecorder()
		(&handler{}).ServeHTTP(out, req)
		if out.Code != http.StatusUnauthorized {
			t.Fatalf("Unauthorised telemetry status = %d; want 401", out.Code)
		}
		if strings.Contains(out.Body.String(), "owned-telemetry-test-key") {
			t.Fatal("Credential leaked")
		}
	}
}

func telemetryFixture(t *testing.T) (string, string, time.Time) {
	t.Helper()
	root := t.TempDir()
	conf, out := filepath.Join(root, "conf"), filepath.Join(root, "feedback")
	for _, p := range []string{conf, filepath.Join(out, "records"), filepath.Join(out, "batches"), filepath.Join(out, "held")} {
		if err := os.MkdirAll(p, 0700); err != nil {
			t.Fatal(err)
		}
	}
	return conf, out, time.Date(2026, 11, 7, 10, 0, 0, 0, time.UTC)
}
func telemetryState(t *testing.T, conf, name, queued string) {
	t.Helper()
	dir := filepath.Join(conf, name)
	if err := os.Mkdir(dir, 0700); err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(map[string]interface{}{"queued_at": queued, "cmd": map[string]string{"accesskey": "PRIVATE-KEY", "email": "private@fixture.invalid", "template": "PRIVATE-BODY"}})
	if err := os.WriteFile(filepath.Join(dir, "state.json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
}
func TestTelemetryCountsAndAgesWithoutExposingContent(t *testing.T) {
	conf, out, at := telemetryFixture(t)
	telemetryState(t, conf, "send-owned", at.Add(-120*time.Second).Format(time.RFC3339Nano))
	for _, part := range []string{"records", "batches", "held"} {
		path := filepath.Join(out, part, "PRIVATE-RECIPIENT.json")
		if err := os.WriteFile(path, []byte("PRIVATE-KEY PRIVATE-BODY"), 0600); err != nil {
			t.Fatal(err)
		}
		if err := os.Chtimes(path, at.Add(-90*time.Second), at.Add(-90*time.Second)); err != nil {
			t.Fatal(err)
		}
	}
	before, _ := os.ReadFile(filepath.Join(conf, "send-owned", "state.json"))
	report := collectTelemetry(context.Background(), conf, out, at, 100)
	if !report.Complete || report.Campaigns.Spools != 1 || report.Campaigns.UnknownAge != 0 || report.Campaigns.OldestAge == nil || *report.Campaigns.OldestAge != 120 {
		t.Fatalf("Unexpected campaigns: %+v", report.Campaigns)
	}
	for _, value := range report.Feedback {
		if !value.Complete || value.Files != 1 || value.OldestAge == nil || *value.OldestAge != 90 {
			t.Fatalf("Unexpected feedback: %+v", value)
		}
	}
	raw, _ := json.Marshal(report)
	for _, secret := range []string{"PRIVATE", "private@fixture.invalid", conf, out, "send-owned"} {
		if strings.Contains(string(raw), secret) {
			t.Fatalf("Telemetry leaked %q", secret)
		}
	}
	after, _ := os.ReadFile(filepath.Join(conf, "send-owned", "state.json"))
	if !bytes.Equal(before, after) {
		t.Fatal("Observation modified state")
	}
}
func TestTelemetryEmptyQueueHasNoInventedAge(t *testing.T) {
	conf, out, at := telemetryFixture(t)
	report := collectTelemetry(context.Background(), conf, out, at, 100)
	if !report.Complete || report.Campaigns.Spools != 0 || report.Campaigns.OldestAge != nil || report.Campaigns.Active == nil {
		t.Fatalf("Unexpected empty report: %+v", report)
	}
	for _, value := range report.Feedback {
		if value.Files != 0 || value.OldestAge != nil {
			t.Fatal("Empty feedback age invented")
		}
	}
}
func TestTelemetryLegacyCorruptAndFutureQueueStateRemainUnknown(t *testing.T) {
	for _, kind := range []string{"legacy", "corrupt", "future", "oversize", "symlink"} {
		t.Run(kind, func(t *testing.T) {
			conf, out, at := telemetryFixture(t)
			telemetryState(t, conf, "send-owned", at.Add(-time.Hour).Format(time.RFC3339Nano))
			path := filepath.Join(conf, "send-owned", "state.json")
			switch kind {
			case "legacy":
				os.WriteFile(path, []byte("{}"), 0600)
			case "corrupt":
				os.WriteFile(path, []byte("{"), 0600)
			case "future":
				telemetryStateBytes, _ := json.Marshal(map[string]string{"queued_at": at.Add(time.Hour).Format(time.RFC3339Nano)})
				os.WriteFile(path, telemetryStateBytes, 0600)
			case "oversize":
				os.WriteFile(path, bytes.Repeat([]byte("x"), telemetryMaxStateBytes+1), 0600)
			case "symlink":
				os.Remove(path)
				target := filepath.Join(t.TempDir(), "outside.json")
				os.WriteFile(target, []byte("PRIVATE-EXTERNAL"), 0600)
				if err := os.Symlink(target, path); err != nil {
					t.Fatal(err)
				}
			}
			report := collectTelemetry(context.Background(), conf, out, at, 100)
			if report.Complete || report.Campaigns.UnknownAge != 1 || report.Campaigns.OldestAge != nil {
				t.Fatalf("Unknown state passed: %+v", report.Campaigns)
			}
		})
	}
}
func TestTelemetryDoesNotFollowDirectoryOrFeedbackSymlinks(t *testing.T) {
	conf, out, at := telemetryFixture(t)
	outside := t.TempDir()
	sentinel := filepath.Join(outside, "owned.json")
	os.WriteFile(sentinel, []byte("PRIVATE-SENTINEL"), 0600)
	if err := os.Symlink(outside, filepath.Join(conf, "send-link")); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(sentinel, filepath.Join(out, "records", "linked.json")); err != nil {
		t.Fatal(err)
	}
	report := collectTelemetry(context.Background(), conf, out, at, 100)
	if report.Complete || report.Campaigns.Spools != 0 || report.Feedback["records"].Files != 0 {
		t.Fatal("Symlinks counted or followed")
	}
	raw, _ := os.ReadFile(sentinel)
	if string(raw) != "PRIVATE-SENTINEL" {
		t.Fatal("Sentinel changed")
	}
	os.RemoveAll(filepath.Join(out, "batches"))
	os.Symlink(outside, filepath.Join(out, "batches"))
	report = collectTelemetry(context.Background(), conf, out, at, 100)
	if report.Feedback["batches"].Complete {
		t.Fatal("Symlink directory passed")
	}
}
func TestTelemetryLimitsCancellationMissingDirectoriesAndClockSkew(t *testing.T) {
	conf, out, at := telemetryFixture(t)
	for i := 0; i < 5; i++ {
		os.WriteFile(filepath.Join(out, "records", fmt.Sprintf("%d.json", i)), []byte("{}"), 0600)
	}
	for i := 0; i < 5; i++ {
		p := filepath.Join(out, "records", fmt.Sprintf("%d.json", i))
		os.Chtimes(p, at, at)
	}
	if !collectTelemetry(context.Background(), conf, out, at, 100).Complete {
		t.Fatal("Unlimited control must pass")
	}
	limited := collectTelemetry(context.Background(), conf, out, at, 2)
	if limited.Complete {
		t.Fatal("Truncated scan passed")
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if collectTelemetry(ctx, conf, out, at, 100).Complete {
		t.Fatal("Cancelled scan passed")
	}
	missing := collectTelemetry(context.Background(), filepath.Join(conf, "missing"), out, at, 100)
	if missing.Complete || missing.Campaigns.Complete {
		t.Fatal("Missing directory passed")
	}
	path := filepath.Join(out, "records", "0.json")
	os.Chtimes(path, at.Add(time.Hour), at.Add(time.Hour))
	if collectTelemetry(context.Background(), conf, out, at, 100).Feedback["records"].Complete {
		t.Fatal("Future file timestamp passed")
	}
}
func TestTelemetryTemporaryFilesAreSeparateFromCommittedRecords(t *testing.T) {
	conf, out, at := telemetryFixture(t)
	path := filepath.Join(out, "records", ".pending-owned")
	os.WriteFile(path, []byte("private"), 0600)
	os.Chtimes(path, at.Add(-600*time.Second), at.Add(-600*time.Second))
	report := collectTelemetry(context.Background(), conf, out, at, 100)
	stats := report.Feedback["records"]
	if !stats.Complete || stats.Files != 0 || stats.TemporaryFiles != 1 || stats.OldestTemporaryAge == nil || *stats.OldestTemporaryAge != 600 {
		t.Fatalf("Wrong temporary-file accounting: %+v", stats)
	}
}
func TestTelemetryBusyRuntimeReturnsPartialRatherThanBlocking(t *testing.T) {
	conf, out, at := telemetryFixture(t)
	allStatesLock.Lock()
	report := collectTelemetry(context.Background(), conf, out, at, 100)
	allStatesLock.Unlock()
	if report.Complete || report.Campaigns.Active != nil {
		t.Fatal("Busy runtime presented as complete")
	}
}
func TestTelemetryHTTPContractAndCacheAreReadOnly(t *testing.T) {
	conf, out, _ := telemetryFixture(t)
	oldConfig, oldRoot, oldFeedback, oldCache, oldAt := config, telemetryConfRoot, feedbackRoot, telemetryCached, telemetryCachedAt
	config.AccessKey = "owned-telemetry-test-key"
	telemetryConfRoot = conf
	feedbackRoot = out
	telemetryCached = nil
	t.Cleanup(func() {
		config = oldConfig
		telemetryConfRoot = oldRoot
		feedbackRoot = oldFeedback
		telemetryCached = oldCache
		telemetryCachedAt = oldAt
	})
	request := func(method, path, body string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(method, "http://management.invalid"+path, strings.NewReader(body))
		r.Header.Set("Authorization", "Bearer "+config.AccessKey)
		w := httptest.NewRecorder()
		(&handler{}).ServeHTTP(w, r)
		return w
	}
	for _, method := range []string{"POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"} {
		w := request(method, "/telemetry", "")
		if w.Code != 405 || w.Header().Get("Allow") != "GET" {
			t.Fatalf("Unsupported method %s: %d", method, w.Code)
		}
	}
	for _, p := range []string{"/telemetry?root=/etc", "/telemetry?accesskey=PRIVATE"} {
		if request("GET", p, "").Code != 400 {
			t.Fatal("Query parameters accepted")
		}
	}
	if request("GET", "/telemetry", "{}").Code != 400 {
		t.Fatal("Body accepted")
	}
	telemetryMu.Lock()
	busy := request("GET", "/telemetry", "")
	telemetryMu.Unlock()
	if busy.Code != 503 {
		t.Fatal("Concurrent scan was not bounded")
	}
	first := request("GET", "/telemetry", "")
	if first.Code != 200 || first.Header().Get("Cache-Control") != "no-store" || first.Header().Get("Content-Type") != "application/json" {
		t.Fatal("Invalid telemetry response")
	}
	os.WriteFile(filepath.Join(out, "records", "new.json"), []byte("{}"), 0600)
	cached := request("GET", "/telemetry", "")
	if !bytes.Equal(first.Body.Bytes(), cached.Body.Bytes()) {
		t.Fatal("Short cache did not bound repeated collection")
	}
	telemetryCachedAt = time.Now().Add(-2 * telemetryCacheTime)
	fresh := request("GET", "/telemetry", "")
	var report telemetryReport
	json.Unmarshal(fresh.Body.Bytes(), &report)
	if report.Feedback["records"].Files != 1 {
		t.Fatal("Expired cache did not refresh")
	}
	config.AccessKey = ""
	if request("GET", "/telemetry", "").Code != 401 {
		t.Fatal("Unconfigured authentication accepted")
	}
}
func TestTelemetryQueuedTimestampSurvivesStateSaveAndReload(t *testing.T) {
	conf, _, at := telemetryFixture(t)
	state := SendListsState{QueuedAt: at.Format(time.RFC3339Nano), CmdData: &SendListsCmd{}, statefile: filepath.Join(conf, "state.json"), statefiletmp: filepath.Join(conf, "state.tmp")}
	state.Save()
	raw, err := os.ReadFile(state.statefile)
	if err != nil {
		t.Fatal(err)
	}
	var loaded SendListsState
	if json.Unmarshal(raw, &loaded) != nil || loaded.QueuedAt != state.QueuedAt {
		t.Fatal("Queue timestamp was not persisted")
	}
}

func TestTelemetryConcurrentFeedbackUpdatesDoNotBlockOrMutate(t *testing.T) {
	conf, out, _ := telemetryFixture(t)
	dir := filepath.Join(out, "records")
	done := make(chan error, 1)
	go func() {
		for i := 0; i < 80; i++ {
			tmp := filepath.Join(dir, ".pending-owned")
			target := filepath.Join(dir, "owned.json")
			if err := os.WriteFile(tmp, []byte("PRIVATE-PAYLOAD"), 0600); err != nil {
				done <- err
				return
			}
			if err := os.Rename(tmp, target); err != nil {
				done <- err
				return
			}
		}
		done <- nil
	}()
	for i := 0; i < 40; i++ {
		value := collectTelemetry(context.Background(), conf, out, time.Now(), 100)
		stats := value.Feedback["records"]
		if stats.Files > 1 || stats.TemporaryFiles > 1 {
			t.Fatal("Unexpected concurrent observation")
		}
	}
	if err := <-done; err != nil {
		t.Fatal(err)
	}
	value := collectTelemetry(context.Background(), conf, out, time.Now(), 100)
	if !value.Complete || value.Feedback["records"].Files != 1 || value.Feedback["records"].TemporaryFiles != 0 {
		t.Fatalf("Final coherent scan failed: %+v", value)
	}
	payload, _ := os.ReadFile(filepath.Join(dir, "owned.json"))
	if string(payload) != "PRIVATE-PAYLOAD" {
		t.Fatal("Observation changed payload")
	}
}
func TestTelemetryEmptyCancelledScanIsNotHealthy(t *testing.T) {
	conf, out, at := telemetryFixture(t)
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if collectTelemetry(ctx, conf, out, at, 100).Complete {
		t.Fatal("Cancelled empty scan passed")
	}
	alias := filepath.Join(t.TempDir(), "conf-link")
	os.Symlink(conf, alias)
	if collectTelemetry(context.Background(), alias, out, at, 100).Campaigns.Complete {
		t.Fatal("Symlink root passed")
	}
}
