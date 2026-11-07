package sender

import "strings"

// Preserve all other fields, body delimiters and folded continuations. A
// preview must not advertise an actionable mailing-list unsubscribe header.
func previewHeaders(headers string) string {
	lines := strings.Split(strings.ReplaceAll(strings.ReplaceAll(headers, "\r\n", "\n"), "\r", "\n"), "\n")
	result := make([]string, 0, len(lines))
	drop := false
	fields := true
	for _, line := range lines {
		if fields && line == "" {
			fields = false
			drop = false
		}
		if fields && !strings.HasPrefix(line, " ") && !strings.HasPrefix(line, "\t") {
			name, _, _ := strings.Cut(line, ":")
			name = strings.TrimSpace(name)
			drop = strings.EqualFold(name, "List-Unsubscribe") || strings.EqualFold(name, "List-Unsubscribe-Post")
		}
		if !drop {
			result = append(result, line)
		}
	}
	return strings.Join(result, "\n")
}
