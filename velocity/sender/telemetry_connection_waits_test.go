package sender

import (
	"context"
	"testing"
	"time"
)

func waitBudget() *telemetryBudget {
	return &telemetryBudget{remaining: 100, deadline: time.Now().Add(time.Second), ctx: context.Background()}
}
func TestCurrentConnectionWaitsAreNonblockingPrivateAndRemovedOnGrant(t *testing.T) {
	s := &Sender{}
	at := time.Now()
	a := s.connectionPriority.add(true)
	a.queuedAt = at.Add(-360 * time.Second)
	b := s.connectionPriority.add(false)
	b.queuedAt = at.Add(-120 * time.Second)
	r := connectionWaitTelemetry(s, at, waitBudget())
	if !r.Complete || *r.Transactional.Waiting != 1 || *r.Bulk.Waiting != 1 || *r.Transactional.OldestAge != 360 || *r.Bulk.OldestAge != 120 {
		t.Fatalf("%+v", r)
	}
	s.connectionPriority.remove(a)
	r = connectionWaitTelemetry(s, at, waitBudget())
	if *r.Transactional.Waiting != 0 || r.Transactional.OldestAge != nil {
		t.Fatal("completed request retained")
	}
	s.lock.Lock()
	r = connectionWaitTelemetry(s, at, waitBudget())
	s.lock.Unlock()
	if r.Complete || r.Bulk.Waiting != nil || r.Transactional.Waiting != nil {
		t.Fatal("busy runtime falsely reported empty")
	}
}
func TestCurrentConnectionWaitsRetainUnknownAgeAndScanBounds(t *testing.T) {
	s := &Sender{}
	at := time.Now()
	a := s.connectionPriority.add(true)
	a.queuedAt = time.Time{}
	r := connectionWaitTelemetry(s, at, waitBudget())
	if r.Complete || r.Transactional.UnknownAge != 1 {
		t.Fatal("missing age reported healthy")
	}
	budget := waitBudget()
	budget.remaining = 0
	r = connectionWaitTelemetry(s, at, budget)
	if r.Complete {
		t.Fatal("bounded scan reported complete")
	}
}
