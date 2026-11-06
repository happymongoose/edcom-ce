package sender

import (
	"bytes"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"syscall"
	"time"
)

var feedbackRoot = "/conf/feedback-v1"
var feedbackWake = make(chan struct{}, 1)
var feedbackLock *os.File
var feedbackClient = &http.Client{Timeout: 20 * time.Second,
	CheckRedirect: func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }}

type feedbackRecord struct {
	ID     string `json:"id"`
	Event  Event  `json:"event"`
	Digest string `json:"sha256"`
}
type feedbackBatch struct {
	ID      string   `json:"id"`
	Records []string `json:"records"`
	Events  []Event  `json:"events"`
}
type feedbackReceipt struct {
	Format  int    `json:"format"`
	BatchID string `json:"batch_id"`
	Owned   bool   `json:"owned"`
	Status  string `json:"status"`
}

func feedbackDirs() error {
	if err := os.Mkdir(feedbackRoot, 0700); err == nil {
		if err = syncDirectory(filepath.Dir(feedbackRoot)); err != nil {
			return err
		}
	} else if !os.IsExist(err) {
		return err
	}
	for _, part := range []string{"records", "batches", "held"} {
		if err := os.Mkdir(filepath.Join(feedbackRoot, part), 0700); err == nil {
			if err = syncDirectory(feedbackRoot); err != nil {
				return err
			}
		} else if !os.IsExist(err) {
			return err
		}
	}
	return nil
}

func syncDirectory(path string) error {
	dir, err := os.Open(path)
	if err != nil {
		return err
	}
	defer dir.Close()
	return dir.Sync()
}

func atomicFeedbackFile(path string, raw []byte) error {
	dir := filepath.Dir(path)
	f, err := os.CreateTemp(dir, ".pending-")
	if err != nil {
		return err
	}
	name := f.Name()
	defer os.Remove(name)
	if err = f.Chmod(0600); err != nil {
		f.Close()
		return err
	}
	if _, err = f.Write(raw); err != nil {
		f.Close()
		return err
	}
	if err = f.Sync(); err != nil {
		f.Close()
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	if err = os.Rename(name, path); err != nil {
		return err
	}
	return syncDirectory(dir)
}

func feedbackID() string {
	var raw [16]byte
	if _, err := rand.Read(raw[:]); err != nil {
		panic("Feedback identity unavailable")
	}
	return hex.EncodeToString(raw[:])
}

func persistFeedback(id string, ev Event) error {
	if err := feedbackDirs(); err != nil {
		return err
	}
	if ev.Count == 0 {
		ev.Count = 1
	}
	ev.EventID = id
	eventRaw, err := json.Marshal(ev)
	if err != nil {
		return err
	}
	digest := sha256.Sum256(eventRaw)
	raw, err := json.Marshal(feedbackRecord{ID: id, Event: ev, Digest: hex.EncodeToString(digest[:])})
	if err != nil {
		return err
	}
	if len(raw) > 128*1024 {
		return errors.New("feedback record exceeds limit")
	}
	return atomicFeedbackFile(filepath.Join(feedbackRoot, "records", id+".json"), raw)
}

// Producers cannot report local acceptance until their feedback is on disk.
// Failed storage applies backpressure; it does not drop the only event copy.
func queueEvent(ev Event) { queueEventID(feedbackID(), ev) }

func queueEventID(id string, ev Event) {
	for {
		if err := persistFeedback(id, ev); err == nil {
			break
		}
		trace.Printf(":FEEDBACK:::Outbox write failed; producer is blocked")
		time.Sleep(time.Second)
	}
	select {
	case feedbackWake <- struct{}{}:
	default:
	}
}

func readFeedbackFile(path string, value interface{}) error {
	f, err := os.Open(path)
	if err != nil {
		return err
	}
	defer f.Close()
	raw, err := io.ReadAll(io.LimitReader(f, 2*1024*1024+1))
	if err != nil {
		return err
	}
	if len(raw) > 2*1024*1024 {
		return errors.New("feedback file exceeds limit")
	}
	return json.Unmarshal(raw, value)
}

func feedbackFiles(part string) ([]string, error) {
	entries, err := os.ReadDir(filepath.Join(feedbackRoot, part))
	if err != nil {
		return nil, err
	}
	files := []string{}
	for _, entry := range entries {
		if entry.Type().IsRegular() && strings.HasSuffix(entry.Name(), ".json") {
			files = append(files, filepath.Join(feedbackRoot, part, entry.Name()))
		}
	}
	sort.Strings(files)
	return files, nil
}

func validFeedbackID(id string) bool {
	if len(id) != 32 && len(id) != 64 {
		return false
	}
	_, err := hex.DecodeString(id)
	return err == nil && strings.ToLower(id) == id
}

func holdFeedback(path string) error {
	// Quarantine by same-filesystem rename. Large legacy files are streamed for
	// hashing, never read into memory or duplicated on an already-full disk.
	file, err := os.Open(path)
	if err != nil {
		return err
	}
	digest := sha256.New()
	_, err = io.Copy(digest, file)
	file.Close()
	if err != nil {
		return err
	}
	target := filepath.Join(feedbackRoot, "held", filepath.Base(path)+"-"+hex.EncodeToString(digest.Sum(nil))+".json")
	if err = os.Chmod(path, 0600); err != nil {
		return err
	}
	if err = os.Rename(path, target); err != nil {
		return err
	}
	if err = syncDirectory(filepath.Dir(target)); err != nil {
		return err
	}
	return syncDirectory(filepath.Dir(path))
}

func feedbackBatchID(batch *feedbackBatch) string {
	raw, _ := json.Marshal(struct {
		Records []string `json:"records"`
		Events  []Event  `json:"events"`
	}{batch.Records, batch.Events})
	digest := sha256.Sum256(raw)
	return hex.EncodeToString(digest[:])
}

func nextFeedbackBatch() (*feedbackBatch, string, error) {
	files, err := feedbackFiles("batches")
	if err != nil {
		return nil, "", err
	}
	if len(files) > 0 {
		var batch feedbackBatch
		if err = readFeedbackFile(files[0], &batch); err != nil {
			if held := holdFeedback(files[0]); held != nil {
				return nil, "", held
			}
			trace.Printf(":FEEDBACK:::Corrupt batch held for review")
			return nil, "", errors.New("held corrupt batch")
		}
		if !validFeedbackID(batch.ID) || batch.ID != feedbackBatchID(&batch) || len(batch.Events) == 0 || len(batch.Events) > 1024 || len(batch.Events) != len(batch.Records) {
			if err = holdFeedback(files[0]); err != nil {
				return nil, "", err
			}
			return nil, "", errors.New("held invalid batch")
		}
		for _, id := range batch.Records {
			if !validFeedbackID(id) {
				if err = holdFeedback(files[0]); err != nil {
					return nil, "", err
				}
				return nil, "", errors.New("held invalid record identity")
			}
		}
		return &batch, files[0], nil
	}
	files, err = feedbackFiles("records")
	if err != nil || len(files) == 0 {
		return nil, "", err
	}
	batch := &feedbackBatch{}
	size := 0
	// Oldest first: random record IDs must not starve earlier feedback.
	sort.SliceStable(files, func(i, j int) bool {
		a, ea := os.Stat(files[i])
		b, eb := os.Stat(files[j])
		if ea != nil || eb != nil {
			return files[i] < files[j]
		}
		if a.ModTime().Equal(b.ModTime()) {
			return files[i] < files[j]
		}
		return a.ModTime().Before(b.ModTime())
	})
	for _, path := range files {
		var record feedbackRecord
		if err = readFeedbackFile(path, &record); err != nil || !validFeedbackID(record.ID) || filepath.Base(path) != record.ID+".json" {
			if err = holdFeedback(path); err != nil {
				return nil, "", err
			}
			trace.Printf(":FEEDBACK:::Corrupt record held for review")
			continue
		}
		raw, _ := json.Marshal(record.Event)
		recordDigest := sha256.Sum256(raw)
		if record.Digest != hex.EncodeToString(recordDigest[:]) {
			if err = holdFeedback(path); err != nil {
				return nil, "", err
			}
			continue
		}
		if len(batch.Events) > 0 && size+len(raw) > 1024*1024 {
			break
		}
		size += len(raw)
		batch.Records = append(batch.Records, record.ID)
		batch.Events = append(batch.Events, record.Event)
		if len(batch.Events) >= 1024 {
			break
		}
	}
	if len(batch.Events) == 0 {
		return nil, "", nil
	}
	batch.ID = feedbackBatchID(batch)
	raw, err := json.Marshal(batch)
	if err != nil {
		return nil, "", err
	}
	path := filepath.Join(feedbackRoot, "batches", batch.ID+".json")
	if err = atomicFeedbackFile(path, raw); err != nil {
		return nil, "", err
	}
	return batch, path, nil
}

func flushFeedback() (bool, error) {
	batch, path, err := nextFeedbackBatch()
	if err != nil || batch == nil {
		return false, err
	}
	sink := mainSender.GetSinkID()
	if sink == "" {
		return false, errors.New("sending sink not configured")
	}
	message := EventMsg{Format: 1, BatchID: batch.ID, AccessKey: config.AccessKey, Events: batch.Events, StatEvents: []Event{}}
	raw, err := json.Marshal(message)
	if err != nil {
		return false, err
	}
	req, err := http.NewRequest("POST", fmt.Sprintf("%s/api/events/%s", config.UpstreamURL, sink), bytes.NewReader(raw))
	if err != nil {
		return false, err
	}
	req.Header.Set("Content-Type", "application/json")
	response, err := feedbackClient.Do(req)
	if err != nil {
		return false, errors.New("feedback transport unavailable")
	}
	defer response.Body.Close()
	if response.StatusCode != 200 && response.StatusCode != 202 {
		return false, errors.New("feedback not acknowledged")
	}
	var receipt feedbackReceipt
	if err = json.NewDecoder(io.LimitReader(response.Body, 16384)).Decode(&receipt); err != nil {
		return false, errors.New("invalid feedback receipt")
	}
	if receipt.Format != 1 || !receipt.Owned || receipt.BatchID != batch.ID ||
		(receipt.Status != "pending" && receipt.Status != "processing" && receipt.Status != "held" && receipt.Status != "applied") {
		return false, errors.New("feedback receipt does not establish ownership")
	}
	// The manifest remains until all source records have been removed durably.
	// A crash anywhere here retries the SAME batch, which the receiver dedupes.
	for _, id := range batch.Records {
		err = os.Remove(filepath.Join(feedbackRoot, "records", id+".json"))
		if err != nil && !os.IsNotExist(err) {
			return false, err
		}
	}
	if err = syncDirectory(filepath.Join(feedbackRoot, "records")); err != nil {
		return false, err
	}
	if err = os.Remove(path); err != nil {
		return false, err
	}
	if err = syncDirectory(filepath.Join(feedbackRoot, "batches")); err != nil {
		return false, err
	}
	if receipt.Status == "held" {
		trace.Printf(":FEEDBACK:::Upstream durably holds a batch requiring operator review")
	}
	return true, nil
}

func initTracking() {
	if err := feedbackDirs(); err != nil {
		panic("Feedback storage unavailable")
	}
	file, err := os.OpenFile(filepath.Join(feedbackRoot, "owner.lock"), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		panic("Feedback lock unavailable")
	}
	if err = syscall.Flock(int(file.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		file.Close()
		panic("Feedback outbox is already owned")
	}
	feedbackLock = file
	// Old saved buffers have no replay-safe identity/acceptance evidence.
	// Retain them visibly, without guessing whether their effects already happened.
	for _, path := range []string{eventFile, eventFileTmp} {
		if _, err = os.Stat(path); err == nil {
			if err = holdFeedback(path); err != nil {
				panic("Legacy feedback could not be retained")
			}
			trace.Printf(":FEEDBACK:::Legacy saved buffer held; operator reconciliation required")
		}
	}
	go sendEvents()
}

func sendEvents() {
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	backoff := time.Second
	notBefore := time.Time{}
	for {
		select {
		case <-feedbackWake:
			time.Sleep(100 * time.Millisecond)
		case <-ticker.C:
		}
		if time.Now().Before(notBefore) {
			continue
		}
		for i := 0; i < 10; i++ {
			progress, err := flushFeedback()
			if err != nil {
				trace.Printf(":FEEDBACK:::Delivery deferred; durable outbox retained")
				var jitter [1]byte
				rand.Read(jitter[:])
				notBefore = time.Now().Add(backoff + time.Duration(jitter[0])*backoff/1024)
				if backoff < 60*time.Second {
					backoff *= 2
				}
				if backoff > 60*time.Second {
					backoff = 60 * time.Second
				}
				break
			}
			backoff = time.Second
			notBefore = time.Time{}
			if !progress {
				break
			}
		}
	}
}
