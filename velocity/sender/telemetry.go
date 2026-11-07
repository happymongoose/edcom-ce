package sender

// Management-only, aggregate observations. This endpoint never mutates spool,
// feedback, recipients, settings or delivery ownership.
import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

const telemetryMaxEntries = 10000
const telemetryMaxStateBytes = 2 * 1024 * 1024
const telemetryCacheTime = 15 * time.Second

var telemetryConfRoot = "/conf"
var telemetryMu sync.Mutex
var telemetryCached *telemetryReport
var telemetryCachedAt time.Time

type telemetryFiles struct {
	Files              int      `json:"files"`
	Bytes              int64    `json:"bytes"`
	OldestAge          *float64 `json:"oldest_age_seconds"`
	TemporaryFiles     int      `json:"temporary_files"`
	OldestTemporaryAge *float64 `json:"oldest_temporary_age_seconds"`
	Complete           bool     `json:"complete"`
	Issues             []string `json:"issues"`
}
type telemetryCampaigns struct {
	Spools     int      `json:"spools"`
	Active     *int     `json:"active"`
	UnknownAge int      `json:"unknown_age"`
	OldestAge  *float64 `json:"oldest_age_seconds"`
	Complete   bool     `json:"complete"`
	Issues     []string `json:"issues"`
}
type telemetryReport struct {
	Format     int                       `json:"format"`
	Scope      string                    `json:"scope"`
	ObservedAt string                    `json:"observed_at"`
	Campaigns  telemetryCampaigns        `json:"campaigns"`
	Feedback   map[string]telemetryFiles `json:"feedback"`
	Complete   bool                      `json:"complete"`
}
type telemetryBudget struct {
	remaining int
	deadline  time.Time
	ctx       context.Context
}

func telemetryIssue(issues *[]string, value string) {
	for _, old := range *issues {
		if old == value {
			return
		}
	}
	*issues = append(*issues, value)
}
func (b *telemetryBudget) take() string {
	if b.ctx.Err() != nil {
		return "cancelled"
	}
	if time.Now().After(b.deadline) {
		return "scan_timeout"
	}
	if b.remaining <= 0 {
		return "entry_limit"
	}
	b.remaining--
	return ""
}
func telemetryAge(at, created time.Time) (float64, bool) {
	if created.IsZero() || created.Before(time.Unix(0, 0)) {
		return 0, false
	}
	age := at.Sub(created).Seconds()
	if age < -1 {
		return 0, false
	}
	if age < 0 {
		age = 0
	}
	return age, true
}
func telemetryOldest(dst **float64, value float64) {
	if *dst == nil || value > **dst {
		v := value
		*dst = &v
	}
}
func telemetryOpenRoot(path string) (*os.Root, error) {
	info, err := os.Lstat(path)
	if err != nil {
		return nil, err
	}
	if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return nil, os.ErrInvalid
	}
	return os.OpenRoot(path)
}
func telemetryFileScan(base, part string, at time.Time, b *telemetryBudget) telemetryFiles {
	stats := telemetryFiles{Complete: true, Issues: []string{}}
	fail := func(reason string) { stats.Complete = false; telemetryIssue(&stats.Issues, reason) }
	if reason := b.take(); reason != "" {
		fail(reason)
		return stats
	}
	root, err := telemetryOpenRoot(base)
	if err != nil {
		fail("directory_unavailable")
		return stats
	}
	defer root.Close()
	info, err := root.Lstat(part)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		fail("directory_unavailable")
		return stats
	}
	dir, err := root.Open(part)
	if err != nil {
		fail("directory_unavailable")
		return stats
	}
	defer dir.Close()
	for {
		entries, readErr := dir.ReadDir(128)
		if readErr != nil && readErr != io.EOF {
			fail("directory_unavailable")
			return stats
		}
		for _, entry := range entries {
			if reason := b.take(); reason != "" {
				fail(reason)
				return stats
			}
			info, err := root.Lstat(filepath.Join(part, entry.Name()))
			if err != nil {
				fail("changed_during_scan")
				continue
			}
			if !info.Mode().IsRegular() {
				fail("unexpected_entry")
				continue
			}
			age, valid := telemetryAge(at, info.ModTime())
			if !valid {
				fail("clock_or_timestamp_invalid")
			}
			if strings.HasPrefix(entry.Name(), ".pending-") {
				stats.TemporaryFiles++
				if valid {
					telemetryOldest(&stats.OldestTemporaryAge, age)
				}
				continue
			}
			if !strings.HasSuffix(entry.Name(), ".json") {
				fail("unexpected_entry")
				continue
			}
			stats.Files++
			if info.Size() < 0 || info.Size() > (1<<53)-1-stats.Bytes {
				fail("size_limit")
			} else {
				stats.Bytes += info.Size()
			}
			if valid {
				telemetryOldest(&stats.OldestAge, age)
			}
		}
		if readErr == io.EOF || len(entries) == 0 {
			return stats
		}
	}
}
func telemetryCampaignScan(base string, at time.Time, b *telemetryBudget) telemetryCampaigns {
	stats := telemetryCampaigns{Complete: true, Issues: []string{}}
	fail := func(reason string) { stats.Complete = false; telemetryIssue(&stats.Issues, reason) }
	if reason := b.take(); reason != "" {
		fail(reason)
		return stats
	}
	root, err := telemetryOpenRoot(base)
	if err != nil {
		fail("directory_unavailable")
		return stats
	}
	defer root.Close()
	dir, err := root.Open(".")
	if err != nil {
		fail("directory_unavailable")
		return stats
	}
	defer dir.Close()
	for {
		entries, readErr := dir.ReadDir(128)
		if readErr != nil && readErr != io.EOF {
			fail("directory_unavailable")
			break
		}
		for _, entry := range entries {
			if reason := b.take(); reason != "" {
				fail(reason)
				return stats
			}
			if !strings.HasPrefix(entry.Name(), "send-") {
				continue
			}
			info, err := root.Lstat(entry.Name())
			if err != nil {
				fail("changed_during_scan")
				continue
			}
			if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
				fail("unexpected_entry")
				continue
			}
			stats.Spools++
			path := filepath.Join(entry.Name(), "state.json")
			stateInfo, err := root.Lstat(path)
			if err != nil || !stateInfo.Mode().IsRegular() || stateInfo.Size() > telemetryMaxStateBytes {
				stats.UnknownAge++
				fail("state_unavailable")
				continue
			}
			file, err := root.Open(path)
			if err != nil {
				stats.UnknownAge++
				fail("changed_during_scan")
				continue
			}
			raw, err := io.ReadAll(io.LimitReader(file, telemetryMaxStateBytes+1))
			file.Close()
			var header struct {
				QueuedAt string `json:"queued_at"`
			}
			if err != nil || len(raw) > telemetryMaxStateBytes || json.Unmarshal(raw, &header) != nil {
				stats.UnknownAge++
				fail("state_unavailable")
				continue
			}
			created, err := time.Parse(time.RFC3339Nano, header.QueuedAt)
			age, valid := telemetryAge(at, created)
			if err != nil || !valid {
				stats.UnknownAge++
				fail("queue_timestamp_unavailable")
				continue
			}
			telemetryOldest(&stats.OldestAge, age)
		}
		if readErr == io.EOF || len(entries) == 0 {
			break
		}
	}
	return stats
}
func collectTelemetry(ctx context.Context, conf, outbox string, at time.Time, limit int) telemetryReport {
	budget := telemetryBudget{remaining: limit, deadline: time.Now().Add(2 * time.Second), ctx: ctx}
	report := telemetryReport{Format: 1, Scope: "campaign_spools_and_feedback", ObservedAt: at.UTC().Format(time.RFC3339Nano),
		Feedback: make(map[string]telemetryFiles), Complete: true}
	report.Campaigns = telemetryCampaignScan(conf, at, &budget)
	if allStatesLock.TryLock() {
		count := 0
		valid := true
		for _, states := range allStates {
			if reason := budget.take(); reason != "" {
				report.Campaigns.Complete = false
				telemetryIssue(&report.Campaigns.Issues, reason)
				valid = false
				break
			}
			count += len(states)
		}
		allStatesLock.Unlock()
		if valid {
			report.Campaigns.Active = &count
		}
	} else {
		report.Campaigns.Complete = false
		telemetryIssue(&report.Campaigns.Issues, "runtime_busy")
	}
	report.Complete = report.Campaigns.Complete
	for _, part := range []string{"records", "batches", "held"} {
		stats := telemetryFileScan(outbox, part, at, &budget)
		report.Feedback[part] = stats
		report.Complete = report.Complete && stats.Complete
	}
	return report
}
func serveTelemetry(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("X-Content-Type-Options", "nosniff")
	values := r.Header.Values("Authorization")
	expected := "Bearer " + config.AccessKey
	if config.AccessKey == "" || len(values) != 1 || subtle.ConstantTimeCompare([]byte(values[0]), []byte(expected)) != 1 {
		w.Header().Set("WWW-Authenticate", "Bearer")
		http.Error(w, "Unauthorised", http.StatusUnauthorized)
		return
	}
	if r.Method != http.MethodGet {
		w.Header().Set("Allow", "GET")
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}
	if r.URL.RawQuery != "" || r.ContentLength > 0 || len(r.TransferEncoding) > 0 {
		http.Error(w, "No parameters or request body supported", http.StatusBadRequest)
		return
	}
	if !telemetryMu.TryLock() {
		w.Header().Set("Retry-After", "15")
		http.Error(w, "Observation busy", http.StatusServiceUnavailable)
		return
	}
	defer telemetryMu.Unlock()
	at := time.Now()
	if telemetryCached == nil || at.Sub(telemetryCachedAt) < 0 || at.Sub(telemetryCachedAt) >= telemetryCacheTime {
		value := collectTelemetry(r.Context(), telemetryConfRoot, feedbackRoot, at, telemetryMaxEntries)
		telemetryCached = &value
		telemetryCachedAt = at
	}
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(telemetryCached)
}
