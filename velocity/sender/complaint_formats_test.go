package sender

import (
	"net/mail"
	"strings"
	"testing"
)

// Standards-based synthetic cases; these are not captured provider reports.
// See docs/complaint-report-formats.md for sources and the live acceptance gate.
func TestComplaintPublishedFormatVariants(t *testing.T) {
	for _, tc := range []struct {
		name, originalType, recipient, metadata string
	}{
		{"headers-recipient-redacted", "text/rfc822-headers", "", "Source-IP: 192.0.2.10\r\n"},
		{"headers-recipient-present", "text/rfc822-headers", "Original-Rcpt-To: rfc822; owned@example.invalid\r\n", "Reported-Domain: sender.invalid\r\n"},
		{"full-original", "message/rfc822", "Original-Rcpt-To: rfc822; owned@example.invalid\r\n", "Original-Mail-From: <sender@example.invalid>\r\n"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			raw := string(arfFixture("/l", tc.recipient))
			raw = strings.Replace(raw, "text/rfc822-headers", tc.originalType, 1)
			raw = strings.Replace(raw, "Version: 1\r\n", "Version: 1\r\n"+tc.metadata, 1)
			raw = strings.Replace(raw, "List-Unsubscribe: <", "List-Unsubscribe:\r\n\t<", 1)
			if tc.originalType == "message/rfc822" {
				raw = strings.Replace(raw, "\r\n\r\n--fixture-boundary--", "\r\n\r\nOwned synthetic body.\r\n--fixture-boundary--", 1)
			}
			event, reason := complaintEvent([]byte(raw), func([]byte, mail.Header) bool { return true })
			if event == nil || reason != "verified" || event.CampID != "fixture-send" || event.UID != "fixture-uid" {
				t.Fatalf("lost original identity: %s", reason)
			}
			if tc.recipient == "" && event.Email != "" {
				t.Fatal("invented a redacted recipient")
			}
			// The same realistic structure must not confer provider trust.
			if untrusted, _ := complaintEvent([]byte(raw), func([]byte, mail.Header) bool { return false }); untrusted != nil {
				t.Fatal("structure bypassed provenance")
			}
		})
	}
}

func TestComplaintSelectedHeadersWithoutIdentityRemainUnmatched(t *testing.T) {
	raw := strings.Replace(string(arfFixture("/l", "")), "List-Unsubscribe:", "X-Omitted-Unsubscribe:", 1)
	event, _ := complaintEvent([]byte(raw), func([]byte, mail.Header) bool { return true })
	if event != nil {
		t.Fatal("guessed identity from original Message-ID or other headers")
	}
}
