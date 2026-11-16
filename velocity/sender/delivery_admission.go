package sender

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"strings"
	"time"
)

type nativeAdmission struct {
	Allowed    bool   `json:"allowed"`
	AttemptID  string `json:"attempt_id"`
	ValidForMS int    `json:"valid_for_ms"`
	Reason     string `json:"reason"`
}

func admissionRequest(path string, payload interface{}, result interface{}) (int, error) {
	raw, err := json.Marshal(payload)
	if err != nil {
		return 0, err
	}
	request, err := http.NewRequest("POST", strings.TrimRight(config.UpstreamURL, "/")+"/api/delivery-admissions/"+mainSender.GetSinkID()+path, bytes.NewReader(raw))
	if err != nil {
		return 0, err
	}
	request.Header.Set("Content-Type", "application/json")
	response, err := feedbackClient.Do(request)
	if err != nil {
		return 0, errors.New("admission service unavailable")
	}
	defer response.Body.Close()
	if response.StatusCode != 200 {
		return response.StatusCode, errors.New("admission not confirmed")
	}
	if err = json.NewDecoder(io.LimitReader(response.Body, 16384)).Decode(result); err != nil {
		return response.StatusCode, errors.New("invalid admission response")
	}
	return response.StatusCode, nil
}

func finishNativeAdmission(id, outcome string) bool {
	var receipt struct {
		AttemptID string `json:"attempt_id"`
		Recorded  bool   `json:"recorded"`
		Outcome   string `json:"outcome"`
	}
	_, err := admissionRequest("/finish", map[string]string{"accesskey": config.AccessKey, "attempt_id": id, "outcome": outcome}, &receipt)
	return err == nil && receipt.Recorded && receipt.AttemptID == id && receipt.Outcome == outcome
}

func acquireNativeAdmission(ud UserData) (string, bool, error) {
	candidate := feedbackID()
	send := ud.GetCmd().ID
	email := strings.ToLower(strings.TrimSpace(ud.GetField("Email", "")))
	delivery := ""
	testOwner := ""
	switch data := ud.(type) {
	case *FieldsUserData:
		delivery = data.Cmd.SendID
	case *TestUserData:
		delivery = candidate
		testOwner = data.Cmd.CID
	}
	if delivery == "" {
		return "", false, errors.New("stable delivery identity missing")
	}
	payload := map[string]interface{}{"token_version": 1, "accesskey": config.AccessKey, "attempt_id": candidate,
		"send_id": send, "delivery_id": delivery, "recipient": email}
	if testOwner != "" {
		payload["test_owner"] = testOwner
	}
	started := time.Now()
	var result nativeAdmission
	_, err := admissionRequest("", payload, &result)
	if err != nil {
		// No SMTP command has started. A lost API response can still leave a
		// recorded admission, so reconcile it as definitely not handed off.
		if !finishNativeAdmission(candidate, "rejected") {
			queueEvent(Event{Type: "attempt", GateID: candidate, CampID: send, Email: email, Msg: "rejected"})
		}
		return "", false, err
	}
	if !result.Allowed {
		switch result.Reason {
		case "unsubscribed", "complained", "bounced", "excluded", "already_sent", "funnel_cancelled":
			return "", false, nil
		default:
			return "", false, errors.New("prior delivery outcome requires reconciliation")
		}
	}
	if result.AttemptID != candidate || result.ValidForMS <= 0 || result.ValidForMS > 2000 ||
		time.Since(started) >= time.Duration(result.ValidForMS)*time.Millisecond {
		if !finishNativeAdmission(candidate, "rejected") {
			queueEvent(Event{Type: "attempt", GateID: candidate, CampID: send, Email: email, Msg: "rejected"})
		}
		return "", false, errors.New("admission expired or invalid before handoff")
	}
	return candidate, true, nil
}
