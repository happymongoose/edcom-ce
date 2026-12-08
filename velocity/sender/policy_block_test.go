package sender

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestPermanentPolicyBlock(t *testing.T) {
	for _, tc := range []struct {
		code int
		msg  string
		want bool
	}{
		{550, "permanent failure for one or more recipients (blocked)", true},
		{550, "5.7.1 Delivery not authorized, message refused", true},
		{554, "5.7.1 rejected by policy", true},
		{550, "SPF authentication failed", true},
		{451, "temporarily blocked", false},
		{550, "5.1.1 unknown user", false},
		{552, "5.2.2 mailbox full", false},
		{550, "message too large", false},
	} {
		if got := isPermanentPolicyBlock(tc.code, tc.msg); got != tc.want {
			t.Errorf("%d %q: got %v, want %v", tc.code, tc.msg, got, tc.want)
		}
	}
}

func TestMarketingPolicyRefusalStopsRetriesAndRetainsSMTPCode(t *testing.T) {
	for _, mode := range []string{"policy-rcpt", "policy-data", "data-reject"} {
		t.Run(mode, func(t *testing.T) {
			feedbackFixture(t)
			mainSender.MTAs = map[string]*MTA{"fixture-settings": {}}
			client, _ := transportFixture(t, mode)
			var outcome string
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var doc map[string]interface{}
				if err := json.NewDecoder(r.Body).Decode(&doc); err != nil {
					t.Error(err)
					return
				}
				if strings.HasSuffix(r.URL.Path, "/finish") {
					outcome = doc["outcome"].(string)
					json.NewEncoder(w).Encode(map[string]interface{}{"recorded": true, "attempt_id": doc["attempt_id"], "outcome": outcome})
					return
				}
				if doc["send_id"] != "owned-marketing-send" || doc["delivery_id"] != "owned-batch" {
					t.Error("wrong marketing audience identity")
				}
				json.NewEncoder(w).Encode(map[string]interface{}{"allowed": true, "attempt_id": doc["attempt_id"], "valid_for_ms": 2000})
			}))
			defer server.Close()
			config.UpstreamURL = server.URL
			cmd := &SendListsCmd{APICmd: APICmd{ID: "owned-marketing-send", From: "sender@example.invalid", ReturnPath: "bounce@example.invalid", Subject: "Owned marketing fixture", Template: "<p>Owned fixture</p>"}, SendID: "owned-batch", DeliveryClass: "marketing"}
			compileCmd(&cmd.APICmd)
			user := &FieldsUserData{HeaderMap: map[string]int{"Email": 0}, Fields: map[int]string{0: "owned@example.invalid"}, Cmd: cmd}
			connection := newSenderConn("127.0.0.1", "fixture")
			connection.conn = client
			settings := &MTASettings{IPDomains: map[string]*IPDomains{"127.0.0.1": {Domain: "sender.example.invalid"}},
				Transient: map[string]bool{"blocked": true, "rejected": true}, CustomWaitSecs: map[string][]int{"blocked": {60}, "rejected": {60}}}
			result := connection.send(user, "fixture-settings", "fixture-map", settings, nil)
			if result.retry || result.stattype != SoftStat || outcome != "rejected" {
				t.Fatalf("policy refusal not terminal: %+v, admission %q", result, outcome)
			}
			files, err := feedbackFiles("records")
			if err != nil || len(files) != 1 {
				t.Fatalf("expected one durable refusal, got %v: %v", files, err)
			}
			var record feedbackRecord
			if err := readFeedbackFile(files[0], &record); err != nil {
				t.Fatal(err)
			}
			if record.Event.Type != "soft" || record.Event.CampID != cmd.ID || record.Event.Email != "owned@example.invalid" || !strings.HasPrefix(record.Event.Msg, "550 ") {
				t.Fatalf("incorrect policy evidence: %+v", record.Event)
			}
		})
	}
}
