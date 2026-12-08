package sender

import (
	"bufio"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/smtp"
	"strings"
	"sync"
	"testing"
	"time"
)

type smtpCapture struct {
	mu       sync.Mutex
	commands []string
	message  string
}

func (c *smtpCapture) add(line string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	c.commands = append(c.commands, line)
}
func (c *smtpCapture) snapshot() ([]string, string) {
	c.mu.Lock()
	defer c.mu.Unlock()
	return append([]string(nil), c.commands...), c.message
}

// Actual TCP and net/smtp exchange, with controllable DATA acceptance/ambiguity.
func transportFixture(t *testing.T, mode string) (*smtp.Client, *smtpCapture) {
	t.Helper()
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	capture := &smtpCapture{}
	done := make(chan struct{})
	t.Cleanup(func() {
		listener.Close()
		select {
		case <-done:
		case <-time.After(3 * time.Second):
			t.Error("SMTP fixture did not stop")
		}
	})
	go func() {
		defer close(done)
		peer, err := listener.Accept()
		if err != nil {
			return
		}
		defer peer.Close()
		peer.SetDeadline(time.Now().Add(5 * time.Second))
		reader := bufio.NewReader(peer)
		fmt.Fprint(peer, "220 fixture ESMTP\r\n")
		for {
			line, err := reader.ReadString('\n')
			if err != nil {
				return
			}
			line = strings.TrimSpace(line)
			capture.add(line)
			switch {
			case strings.HasPrefix(line, "EHLO"):
				fmt.Fprint(peer, "250 fixture\r\n")
			case strings.HasPrefix(line, "MAIL FROM:"):
				fmt.Fprint(peer, "250 sender accepted\r\n")
			case strings.HasPrefix(line, "RCPT TO:"):
				if mode == "rcpt-defer" {
					fmt.Fprint(peer, "451 4.7.650 Temporarily rate limited (S775)\r\n")
				} else if mode == "policy-rcpt" {
					fmt.Fprint(peer, "550 permanent failure for one or more recipients (blocked)\r\n")
				} else if mode == "rcpt-reject" {
					fmt.Fprint(peer, "550 5.1.1 No such user\r\n")
				} else {
					fmt.Fprint(peer, "250 recipient accepted\r\n")
				}
			case line == "DATA":
				fmt.Fprint(peer, "354 continue\r\n")
				var body strings.Builder
				for {
					part, err := reader.ReadString('\n')
					if err != nil {
						return
					}
					if part == ".\r\n" {
						break
					}
					body.WriteString(part)
				}
				capture.mu.Lock()
				capture.message = body.String()
				capture.mu.Unlock()
				if mode == "ambiguous" {
					return
				}
				if mode == "data-reject" {
					fmt.Fprint(peer, "550 5.7.1 Rejected\r\n")
				} else if mode == "policy-data" {
					fmt.Fprint(peer, "550 permanent failure for one or more recipients (blocked)\r\n")
				} else {
					fmt.Fprint(peer, "250 queued\r\n")
				}
			case line == "QUIT":
				fmt.Fprint(peer, "221 bye\r\n")
				return
			default:
				fmt.Fprint(peer, "250 ok\r\n")
			}
		}
	}()
	socket, err := net.Dial("tcp", listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	client, err := smtp.NewClient(socket, "fixture")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { client.Close() })
	return client, capture
}

func TestActualSMTPHandoffHonoursAdmissionAndRetainsUnknown(t *testing.T) {
	for _, mode := range []string{"success", "blocked", "funnel-cancelled", "api-down", "expired", "ambiguous", "rcpt-reject", "rcpt-defer", "data-reject", "finish-down"} {
		t.Run(mode, func(t *testing.T) {
			feedbackFixture(t)
			mainSender.MTAs = map[string]*MTA{"fixture-settings": {}}
			smtpClient, capture := transportFixture(t, mode)
			var mu sync.Mutex
			outcomes := []string{}
			admissions := 0
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				var doc map[string]interface{}
				if err := json.NewDecoder(r.Body).Decode(&doc); err != nil {
					t.Error(err)
					return
				}
				if doc["accesskey"] != "fixture-secret" {
					t.Error("missing authentication")
				}
				if strings.HasSuffix(r.URL.Path, "/finish") {
					mu.Lock()
					outcomes = append(outcomes, doc["outcome"].(string))
					mu.Unlock()
					if mode == "finish-down" {
						w.WriteHeader(503)
						return
					}
					json.NewEncoder(w).Encode(map[string]interface{}{"recorded": true, "attempt_id": doc["attempt_id"], "outcome": doc["outcome"]})
					return
				}
				mu.Lock()
				admissions++
				mu.Unlock()
				if doc["recipient"] != "owned@example.invalid" || doc["send_id"] != "test" {
					t.Error("wrong SMTP admission identity")
				}
				// The authoritative API must be consulted before SMTP MAIL, including when
				// this worker already owns an established connection and a stale audience.
				commands, _ := capture.snapshot()
				for _, command := range commands {
					if strings.HasPrefix(command, "MAIL FROM:") {
						t.Error("MAIL preceded admission")
					}
				}
				if mode == "api-down" {
					w.WriteHeader(503)
					return
				}
				valid := 2000
				if mode == "expired" {
					valid = 1
					time.Sleep(4 * time.Millisecond)
				}
				reason := "unsubscribed"
				if mode == "funnel-cancelled" {
					reason = "funnel_cancelled"
				}
				json.NewEncoder(w).Encode(map[string]interface{}{"allowed": mode != "blocked" && mode != "funnel-cancelled", "attempt_id": doc["attempt_id"], "valid_for_ms": valid, "reason": reason})
			}))
			defer server.Close()
			config.UpstreamURL = server.URL
			cmd := &SendAddrCmd{APICmd: APICmd{ID: "test", From: "sender@example.invalid", ReturnPath: "bounce@example.invalid", Subject: "Transport safety fixture", Template: "<p>Owned fixture</p>"}}
			compileCmd(&cmd.APICmd)
			ud := &TestUserData{Email: "owned@example.invalid", Cmd: cmd}
			connection := newSenderConn("127.0.0.1", "fixture")
			connection.conn = smtpClient
			settings := &MTASettings{IPDomains: map[string]*IPDomains{"127.0.0.1": {Domain: "sender.example.invalid"}}}
			result := connection.send(ud, "fixture-settings", "fixture-map", settings, nil)
			commands, body := capture.snapshot()
			hasMail := false
			for _, command := range commands {
				if strings.HasPrefix(command, "MAIL FROM:") {
					hasMail = true
				}
			}
			if mode == "funnel-cancelled" && result.retry {
				t.Fatal("Cancelled funnel recipient must be retired without retry")
			}
			denied := mode == "blocked" || mode == "funnel-cancelled" || mode == "api-down" || mode == "expired"
			if hasMail == denied {
				t.Fatalf("unexpected SMTP handoff in %s: %v", mode, commands)
			}
			mu.Lock()
			recorded := append([]string(nil), outcomes...)
			count := admissions
			mu.Unlock()
			if count != 1 {
				t.Fatalf("expected one current eligibility request, got %d", count)
			}
			if !denied && mode != "rcpt-reject" && mode != "rcpt-defer" && !strings.Contains(body, "Owned fixture") {
				t.Error("actual SMTP body missing")
			}
			if mode == "success" {
				if testDeliveryOutcome(result) != "delivered" {
					t.Fatal("SMTP 250 was not recognized as acceptance")
				}
				if len(recorded) != 1 || recorded[0] != "sent" {
					t.Fatalf("success not recorded: %v", recorded)
				}
			}
			if mode == "ambiguous" {
				if testDeliveryOutcome(result) == "delivered" {
					t.Fatal("Lost final SMTP response was treated as acceptance")
				}
				if result.retry || len(recorded) != 1 || recorded[0] != "unknown" {
					t.Fatalf("uncertain acceptance could replay: retry=%v outcomes=%v", result.retry, recorded)
				}
			}
			if mode == "rcpt-defer" {
				if testDeliveryOutcome(result) != "deferred" || result.smtpCode != 451 || result.retry || body != "" {
					t.Fatalf("S775 result mislabeled or test sent past RCPT: %+v", result)
				}
			}
			if mode == "rcpt-reject" || mode == "rcpt-defer" || mode == "data-reject" {
				if len(recorded) != 1 || recorded[0] != "rejected" {
					t.Fatalf("known rejection not distinguished: %v", recorded)
				}
			}
			if mode == "finish-down" {
				if result.retry || recordCount(t, "records") != 1 {
					t.Error("unconfirmed outcome not durably retained")
				}
			}
			if (mode == "api-down" || mode == "expired") && !result.retry {
				t.Error("temporary eligibility outage discarded queued recipient")
			}

			if denied && body != "" {
				t.Error("denied recipient received DATA")
			}
			io.Copy(io.Discard, strings.NewReader(body))
		})
	}
}
