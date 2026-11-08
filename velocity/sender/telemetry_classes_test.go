package sender

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"
)

func TestTelemetrySeparatesPersistedDeliveryClassesAndLegacyBulk(t *testing.T) {
	conf, out, at := telemetryFixture(t)
	for i, kind := range []string{"bulk", "transactional", ""} {
		dir := filepath.Join(conf, []string{"send-b", "send-t", "send-legacy"}[i])
		if err := os.Mkdir(dir, 0700); err != nil {
			t.Fatal(err)
		}
		raw, _ := json.Marshal(map[string]interface{}{"queued_at": at.Add(-time.Duration(i+1) * time.Minute).Format(time.RFC3339Nano), "cmd": map[string]string{"deliveryclass": kind}})
		if err := os.WriteFile(filepath.Join(dir, "state.json"), raw, 0600); err != nil {
			t.Fatal(err)
		}
	}
	r := collectTelemetry(context.Background(), conf, out, at, 100)
	if !r.Complete || r.Campaigns.Classes["bulk"].Spools != 2 || r.Campaigns.Classes["transactional"].Spools != 1 || r.Campaigns.Classes["unclassified"].Spools != 0 {
		t.Fatalf("%+v", r.Campaigns)
	}
	if *r.Campaigns.Classes["bulk"].OldestAge != 180 || *r.Campaigns.Classes["transactional"].OldestAge != 120 {
		t.Fatal("class ages changed")
	}
}
func TestTelemetryUnknownClassAndFutureAgeNeverLookEmpty(t *testing.T) {
	for _, kind := range []string{"invalid", "missing", "future"} {
		t.Run(kind, func(t *testing.T) {
			conf, out, at := telemetryFixture(t)
			dir := filepath.Join(conf, "send-owned")
			os.Mkdir(dir, 0700)
			value := map[string]interface{}{"queued_at": at.Add(-time.Minute).Format(time.RFC3339Nano), "cmd": map[string]string{"deliveryclass": "transactional"}}
			if kind == "invalid" {
				value["cmd"] = map[string]string{"deliveryclass": "invented"}
			}
			if kind == "missing" {
				delete(value, "cmd")
			}
			if kind == "future" {
				value["queued_at"] = at.Add(time.Hour).Format(time.RFC3339Nano)
			}
			raw, _ := json.Marshal(value)
			os.WriteFile(filepath.Join(dir, "state.json"), raw, 0600)
			r := collectTelemetry(context.Background(), conf, out, at, 100)
			if r.Complete {
				t.Fatal("unknown work reported complete")
			}
			sum := 0
			unknown := 0
			for _, part := range r.Campaigns.Classes {
				sum += part.Spools
				unknown += part.UnknownAge
			}
			if sum != r.Campaigns.Spools || unknown != r.Campaigns.UnknownAge {
				t.Fatal("class totals disagree")
			}
		})
	}
}
