package sender

import "time"

// Connection selection is protected by Sender.lock. Priority controls which
// eligible waiter gets an existing slot; it never raises limits or preempts SMTP.
type connectionScope struct {
	mta *MTA
	key ConnKey
}
type connectionWaiter struct {
	queuedAt      time.Time
	sequence      uint64
	transactional bool
	scopes        map[connectionScope]bool
}
type connectionPriority struct {
	next    uint64
	waiters map[*connectionWaiter]struct{}
	pools   map[connectionScope]map[*connectionWaiter]bool
	streaks map[connectionScope]int
}

const transactionalBurst = 8

func (p *connectionPriority) add(transactional bool) *connectionWaiter {
	if p.waiters == nil {
		p.waiters = make(map[*connectionWaiter]struct{})
		p.pools = make(map[connectionScope]map[*connectionWaiter]bool)
		p.streaks = make(map[connectionScope]int)
	}
	p.next++
	w := &connectionWaiter{queuedAt: time.Now(), sequence: p.next, transactional: transactional, scopes: make(map[connectionScope]bool)}
	p.waiters[w] = struct{}{}
	return w
}
func (p *connectionPriority) reset(w *connectionWaiter) {
	for scope := range w.scopes {
		p.pools[scope][w] = false
	}
}
func (p *connectionPriority) eligible(scope connectionScope, w *connectionWaiter) {
	if p.pools[scope] == nil {
		p.pools[scope] = make(map[*connectionWaiter]bool)
	}
	p.pools[scope][w] = true
	w.scopes[scope] = true
}
func (p *connectionPriority) turn(scope connectionScope, w *connectionWaiter) bool {
	var urgent, bulk *connectionWaiter
	for candidate, ready := range p.pools[scope] {
		if !ready {
			continue
		}
		if candidate.transactional {
			if urgent == nil || candidate.sequence < urgent.sequence {
				urgent = candidate
			}
		} else if bulk == nil || candidate.sequence < bulk.sequence {
			bulk = candidate
		}
	}
	selected := urgent
	if urgent == nil || (bulk != nil && p.streaks[scope] >= transactionalBurst) {
		selected = bulk
	}
	return selected == w
}
func (p *connectionPriority) granted(scope connectionScope, w *connectionWaiter) {
	if w.transactional {
		if p.streaks[scope] < transactionalBurst {
			p.streaks[scope]++
		}
	} else {
		p.streaks[scope] = 0
	}
}
func (p *connectionPriority) remove(w *connectionWaiter) {
	for scope := range w.scopes {
		delete(p.pools[scope], w)
		if len(p.pools[scope]) == 0 {
			delete(p.pools, scope)
			delete(p.streaks, scope)
		}
	}
	delete(p.waiters, w)
}
func transactionalDelivery(ud UserData) bool {
	data, ok := ud.(*FieldsUserData)
	return ok && data.Cmd != nil && !ud.IsTest() && data.Cmd.DeliveryClass == "transactional"
}
