package sender

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"mime"
	"net/http"
	"net/url"
	"strings"
)

const unsubscribeConfirm = "<!doctype html><html><head><meta name=\"referrer\" content=\"no-referrer\"><title>Unsubscribe</title></head><body><main><h1>Unsubscribe from email</h1><p>Confirm that you want to stop marketing emails from this sender.</p><form method=\"post\"><input type=\"hidden\" name=\"confirm\" value=\"1\"><button type=\"submit\">Unsubscribe</button></form></main></body></html>"

// GET/HEAD are safe for scanners. POST succeeds only after the authoritative
// EDCOM endpoint confirms committed suppression; redirects are never followed.
func handleUnsubscribe(w http.ResponseWriter, r *http.Request, q url.Values) {
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Referrer-Policy", "no-referrer")
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	// Preview messages have no marketing subscription to change. Keep their
	// historical links harmless, including automatic one-click requests.
	if len(q["c"]) == 1 && q.Get("c") == "test" {
		switch r.Method {
		case "GET", "HEAD", "POST":
			w.WriteHeader(http.StatusOK)
			if r.Method != "HEAD" {
				io.WriteString(w, "<!doctype html><html><head><meta name=\"referrer\" content=\"no-referrer\"><title>Preview email</title></head><body><main><h1>Preview email</h1><p>This is a preview email. Unsubscribe links in previews do not change subscriptions.</p></main></body></html>")
			}
		default:
			w.Header().Set("Allow", "GET, HEAD, POST")
			w.WriteHeader(http.StatusMethodNotAllowed)
		}
		return
	}
	switch r.Method {
	case "GET", "HEAD":
		w.WriteHeader(http.StatusOK)
		if r.Method != "HEAD" {
			io.WriteString(w, unsubscribeConfirm)
		}
		return
	case "POST":
	default:
		w.Header().Set("Allow", "GET, HEAD, POST")
		w.WriteHeader(http.StatusMethodNotAllowed)
		return
	}
	body, err := io.ReadAll(io.LimitReader(r.Body, 2049))
	if err != nil || len(body) > 2048 {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	values, err := url.ParseQuery(string(body))
	if err != nil || (len(values["confirm"]) != 1 && len(values["List-Unsubscribe"]) != 1) || (len(values["confirm"]) > 1 || len(values["List-Unsubscribe"]) > 1) || (values.Get("confirm") != "1" && values.Get("List-Unsubscribe") != "One-Click") {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	mediaType, _, mediaErr := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if mediaErr != nil || mediaType != "application/x-www-form-urlencoded" {
		w.WriteHeader(http.StatusUnsupportedMediaType)
		return
	}
	// Native tracking IDs belong to Velocity, not EDCOM's provider-specific
	// tracking tables. Transfer through the authenticated native inbox and wait
	// for its committed applied receipt, retaining the local copy on any failure.
	sink := mainSender.GetSinkID()
	if sink == "" || q.Get("c") == "test" || len(q["c"]) != 1 || len(q["u"]) != 1 || q.Get("u") == "" {
		w.WriteHeader(http.StatusBadRequest)
		return
	}
	event := Event{Type: "unsub", CampID: q.Get("c"), UID: q.Get("u"), Count: 1}
	if tracking := q.Get("r"); tracking != "" {
		event.SinkID, event.SettingsID, event.IP, event.Timestamp = mainSender.FindTrackingID(tracking)
		if event.SinkID == sink {
			event.SinkID = ""
		}
	}
	digest := sha256.Sum256([]byte("unsubscribe:" + sink + ":" + event.CampID + ":" + event.UID))
	event.EventID = hex.EncodeToString(digest[:])
	if err := persistFeedback(event.EventID, event); err != nil {
		w.WriteHeader(http.StatusServiceUnavailable)
		return
	}
	batch := feedbackBatch{Records: []string{event.EventID}, Events: []Event{event}}
	batch.ID = feedbackBatchID(&batch)
	raw, _ := json.Marshal(EventMsg{Format: 1, BatchID: batch.ID, AccessKey: config.AccessKey, Events: batch.Events, StatEvents: []Event{}})
	request, err := http.NewRequest("POST", strings.TrimRight(config.UpstreamURL, "/")+"/api/events/"+sink, bytes.NewReader(raw))
	if err != nil {
		w.WriteHeader(http.StatusServiceUnavailable)
		return
	}
	request.Header.Set("Content-Type", "application/json")
	response, err := feedbackClient.Do(request)
	if err != nil {
		w.WriteHeader(http.StatusServiceUnavailable)
		return
	}
	defer response.Body.Close()
	var receipt feedbackReceipt
	decodeErr := json.NewDecoder(io.LimitReader(response.Body, 16384)).Decode(&receipt)
	if response.StatusCode != 200 || decodeErr != nil || receipt.Format != 1 || !receipt.Owned || receipt.BatchID != batch.ID || receipt.Status != "applied" {
		if response.StatusCode == 400 || response.StatusCode == 403 || response.StatusCode == 404 {
			w.WriteHeader(http.StatusBadRequest)
		} else {
			w.WriteHeader(http.StatusServiceUnavailable)
		}
		io.WriteString(w, "Unsubscribe could not be confirmed. Please retry or contact the sender.")
		return
	}
	w.Header().Set("X-EDCOM-Unsubscribe-Applied", "1")
	io.WriteString(w, string(UNSUB))
}
