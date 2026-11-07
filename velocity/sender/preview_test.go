package sender

import (
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

func TestPreviewUnsubscribeNeverChangesConsent(t *testing.T) {
	// No sender, feedback directory or backend is needed: this path must not
	// invoke any of them, including for historical one-click POST requests.
	old := mainSender
	mainSender = nil
	defer func() { mainSender = old }()
	for _, method := range []string{"GET", "HEAD", "POST", "DELETE"} {
		r := httptest.NewRequest(method, "/l?c=test&t=unsub&u=untrusted", strings.NewReader("List-Unsubscribe=One-Click"))
		w := httptest.NewRecorder()
		handleUnsubscribe(w, r, url.Values{"c": {"test"}, "u": {"untrusted"}})
		expected := http.StatusOK
		if method == "DELETE" {
			expected = http.StatusMethodNotAllowed
		}
		if w.Code != expected {
			t.Fatalf("%s: %d", method, w.Code)
		}
		if w.Header().Get("X-EDCOM-Unsubscribe-Applied") != "" {
			t.Fatal("False suppression receipt")
		}
		if method == "GET" || method == "POST" {
			if !strings.Contains(w.Body.String(), "do not change subscriptions") || strings.Contains(w.Body.String(), "<form") {
				t.Fatal("Preview pretends to change a subscription")
			}
		}
		if method == "HEAD" && w.Body.Len() != 0 {
			t.Fatal("HEAD body")
		}
		if w.Header().Get("Cache-Control") != "no-store" {
			t.Fatal("Missing private cache policy")
		}
	}
}

func TestPreviewHeadersRemoveOnlyListActions(t *testing.T) {
	input := "From: Example\r\nLIST-UNSUBSCRIBE: <https://example.invalid>\r\n continuation\r\nList-Unsubscribe-Post: List-Unsubscribe=One-Click\r\n\tcontinuation\r\nSubject: Keep\r\nX-Other: retained\r\n\r\nList-Unsubscribe: body text"
	got := previewHeaders(input)
	want := "From: Example\nSubject: Keep\nX-Other: retained\n\nList-Unsubscribe: body text"
	if got != want {
		t.Fatalf("Unexpected filtered headers: %q", got)
	}
	if strings.Contains(previewHeaders("From: Test\rList-Unsubscribe: <old>\rList-Unsubscribe-Post: List-Unsubscribe=One-Click\r\r"), "List-Unsubscribe") {
		t.Fatal("Bare CR list actions retained")
	}
	if strings.Contains(previewHeaders(defaultHeaders), "List-Unsubscribe") {
		t.Fatal("Default preview list action retained")
	}
}

func TestPreviewCompilationDoesNotMutateMarketingDefaults(t *testing.T) {
	preview := APICmd{ID: "test"}
	compileCmd(&preview)
	if strings.Contains(preview.headerCompiled.ExecuteString(map[string]interface{}{}), "List-Unsubscribe") {
		t.Fatal("Preview list headers")
	}
	campaign := APICmd{ID: "campaign"}
	compileCmd(&campaign)
	if !strings.Contains(campaign.headerCompiled.ExecuteString(map[string]interface{}{}), "List-Unsubscribe-Post:") {
		t.Fatal("Marketing lost one-click support")
	}
	custom := APICmd{ID: "test", Headers: "From: Test\nList-Unsubscribe: <old>\nSubject: keep\n\n"}
	compileCmd(&custom)
	if strings.Contains(custom.headerCompiled.ExecuteString(map[string]interface{}{}), "List-Unsubscribe") || !strings.Contains(custom.Headers, "List-Unsubscribe") {
		t.Fatal("Custom header copy was not isolated")
	}
}
