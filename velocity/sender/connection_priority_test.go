package sender

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func priorityFixture(t *testing.T) (*Sender, *MTA, ConnKey) {
	t.Helper()
	feedbackFixture(t)
	domain := "priority.example.invalid"
	mxLock.Lock()
	old, had := mxCache[domain]
	mxCache[domain] = DNSCacheEntry{Hosts: []string{"mx.fixture.invalid"}, Expires: time.Now().Add(time.Hour)}
	mxLock.Unlock()
	t.Cleanup(func() {
		mxLock.Lock()
		if had {
			mxCache[domain] = old
		} else {
			delete(mxCache, domain)
		}
		mxLock.Unlock()
	})
	key := ConnKey{IP: "127.0.0.1", MXSuffix: "fixture.invalid"}
	m := &MTA{Settings: &MTASettings{IPSettings: &IPSettings{AllIPs: true}, allIPs: []string{"127.0.0.1"}}, IPLimits: make(map[string]*SendLimits), IPPauses: make(map[string]bool), ipConns: map[ConnKey]*SenderConns{key: {idle: make(SenderConnMap), busy: map[uint64]*SenderConn{1: newSenderConn("127.0.0.1", "mx.fixture.invalid")}, dynamicLimit: 1}}}
	s := &Sender{MTAs: map[string]*MTA{"fixture": m}, nextConnID: 1}
	s.connAvailable = sync.NewCond(&s.lock)
	return s, m, key
}
func priorityUser(class string) *FieldsUserData {
	return &FieldsUserData{HeaderMap: map[string]int{"Email": 0}, Fields: map[int]string{0: "owned@priority.example.invalid"}, Cmd: &SendListsCmd{DeliveryClass: class}}
}
func awaitWaiters(t *testing.T, s *Sender, count int) {
	t.Helper()
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		s.lock.Lock()
		n := len(s.connectionPriority.waiters)
		s.lock.Unlock()
		if n == count {
			return
		}
		time.Sleep(time.Millisecond)
	}
	t.Fatal("connection waiters did not register")
}
func TestConnectionPriorityBulkLoadAndFairness(t *testing.T) {
	s, m, key := priorityFixture(t)
	const bulk = 100
	const urgent = 20
	results := make(chan string, bulk+urgent)
	var abort atomic.Bool
	t.Cleanup(func() { abort.Store(true); s.lock.Lock(); s.connAvailable.Broadcast(); s.lock.Unlock() })
	start := func(class string) {
		go func() {
			_, err, _, gotKey, id, conn, _ := s.GetConn("fixture", priorityUser(class), "owned", 0, abort.Load)
			if err != nil {
				results <- "error: " + err.Error()
				return
			}
			s.lock.Lock()
			results <- class
			delete(m.ipConns[gotKey].busy, id)
			m.ipConns[gotKey].idle[id] = conn
			s.connAvailable.Broadcast()
			s.lock.Unlock()
		}()
	}
	for i := 0; i < bulk; i++ {
		start("bulk")
	}
	awaitWaiters(t, s, bulk)
	for i := 0; i < urgent; i++ {
		start("transactional")
	}
	awaitWaiters(t, s, bulk+urgent)
	s.lock.Lock()
	held := m.ipConns[key].busy[1]
	delete(m.ipConns[key].busy, 1)
	m.ipConns[key].idle[1] = held
	s.connAvailable.Broadcast()
	s.lock.Unlock()
	got := []string{}
	for len(got) < bulk+urgent {
		select {
		case c := <-results:
			got = append(got, c)
		case <-time.After(10 * time.Second):
			t.Fatal("starvation/deadlock", len(got))
		}
	}
	for i := 0; i < 8; i++ {
		if got[i] != "transactional" {
			t.Fatalf("bulk backlog won before urgent message: %v", got[:10])
		}
	}
	if got[8] != "bulk" || got[17] != "bulk" {
		t.Fatalf("bulk starved by transactional burst: %v", got[:20])
	}
	counts := map[string]int{}
	for _, c := range got {
		counts[c]++
	}
	if counts["bulk"] != bulk || counts["transactional"] != urgent {
		t.Fatal(counts)
	}
	awaitWaiters(t, s, 0)
	s.lock.Lock()
	defer s.lock.Unlock()
	if len(s.connectionPriority.pools) != 0 || len(s.connectionPriority.streaks) != 0 {
		t.Fatal("waiter state leaked")
	}
}
func TestConnectionPriorityCancellationAndQuota(t *testing.T) {
	s, m, _ := priorityFixture(t)
	cap := 0
	m.Settings.IPSettings.SendCap = &cap
	var canceled atomic.Bool
	done := make(chan error, 1)
	go func() {
		_, err, _, _, _, _, _ := s.GetConn("fixture", priorityUser("transactional"), "owned", 0, canceled.Load)
		done <- err
	}()
	awaitWaiters(t, s, 1)
	select {
	case <-done:
		t.Fatal("transactional message bypassed zero cap")
	case <-time.After(30 * time.Millisecond):
	}
	canceled.Store(true)
	s.lock.Lock()
	s.connAvailable.Broadcast()
	s.lock.Unlock()
	select {
	case err := <-done:
		if err == nil {
			t.Fatal("missing cancellation")
		}
	case <-time.After(time.Second):
		t.Fatal("cancellation stalled")
	}
	awaitWaiters(t, s, 0)
}
func TestConnectionPriorityClassesAndPersistence(t *testing.T) {
	feedbackFixture(t)
	if transactionalDelivery(priorityUser("")) || transactionalDelivery(priorityUser("bulk")) || transactionalDelivery(&TestUserData{}) || !transactionalDelivery(priorityUser("transactional")) {
		t.Fatal("wrong delivery classification")
	}
	original := SendListsState{CmdData: &SendListsCmd{DeliveryClass: "transactional", APICmd: APICmd{ID: "owned"}}}
	b, err := json.Marshal(original)
	if err != nil {
		t.Fatal(err)
	}
	var restored SendListsState
	if err = json.Unmarshal(b, &restored); err != nil || restored.CmdData.DeliveryClass != "transactional" {
		t.Fatal("priority lost on restart", err)
	}
	restored.statefile = filepath.Join(t.TempDir(), "state.json")
	restored.statefiletmp = restored.statefile + ".tmp"
	restored.Update(&APICmd{ID: "owned"})
	if restored.CmdData.DeliveryClass != "transactional" {
		t.Fatal("template update lost priority")
	}
}
func TestConnectionPriorityRejectsInvalidClass(t *testing.T) {
	feedbackFixture(t)
	for _, class := range []string{`"urgent"`, `true`, `3`, `{}`} {
		request := httptest.NewRequest(http.MethodPost, "/send-lists", strings.NewReader(fmt.Sprintf(`{"accesskey":"fixture-secret","deliveryclass":%s}`, class)))
		response := httptest.NewRecorder()
		(&handler{}).ServeHTTP(response, request)
		if response.Code != http.StatusBadRequest {
			t.Fatalf("invalid class %s accepted: %d", class, response.Code)
		}
	}
}

func TestConnectionPriorityReusesIdleCapacityAcrossMXHosts(t *testing.T) {
	s, m, key := priorityFixture(t)
	m.ipConns[key].busy = make(SenderConnMap)
	m.ipConns[key].idle[1] = newSenderConn("127.0.0.1", "other.fixture.invalid")
	client, capture := transportFixture(t, "success")
	oldIdle := m.ipConns[key].idle[1]
	oldIdle.conn = client
	m.ipConns[key].idle[2] = newSenderConn("127.0.0.1", "second.fixture.invalid")
	s.nextConnID = 2
	var canceled atomic.Bool
	done := make(chan *SenderConn, 1)
	go func() {
		_, err, _, _, _, conn, _ := s.GetConn("fixture", priorityUser("transactional"), "owned", 0, canceled.Load)
		if err != nil {
			done <- nil
			return
		}
		done <- conn
	}()
	select {
	case conn := <-done:
		if conn == nil || conn.mxdomain != "mx.fixture.invalid" {
			t.Fatal("wrong idle connection reused")
		}
		if oldIdle.conn != nil {
			t.Fatal("old idle transport remained open")
		}
		commands, _ := capture.snapshot()
		if len(commands) != 0 {
			t.Fatal("idle replacement issued blocking SMTP commands", commands)
		}
	case <-time.After(time.Second):
		canceled.Store(true)
		s.lock.Lock()
		s.connAvailable.Broadcast()
		s.lock.Unlock()
		<-done
		t.Fatal("idle connection for another MX blocked unused connection capacity")
	}
}
