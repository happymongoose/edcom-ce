package sender

import (
	"bytes"
	"io"
	"net/url"
	"regexp"
	"strings"
)

// Only parameters in EDCOM's generated tracking links need URL encoding.
// Ordinary HTML substitutions retain their existing escaping and defaults.
const trackingURLTag = "!!url:"

var generatedTrackingURL = regexp.MustCompile(`\{\{!!webroot\}\}/l\?[^"'<>\r\n]*`)
var trackingParameter = regexp.MustCompile(`([?&](?:amp;)?p=)\{\{([^{}]+)\}\}`)

func encodeTrackingParameters(template string) string {
	return generatedTrackingURL.ReplaceAllStringFunc(template, func(link string) string {
		return trackingParameter.ReplaceAllStringFunc(link, func(parameter string) string {
			parts := trackingParameter.FindStringSubmatch(parameter)
			if strings.HasPrefix(parts[2], trackingURLTag) {
				return parameter
			}
			return parts[1] + "{{" + trackingURLTag + parts[2] + "}}"
		})
	})
}

func writeTrackingTemplateValue(escapeHTML bool, w io.Writer, tag string, render func(bool, io.Writer, string) (int, error)) (int, error) {
	if !strings.HasPrefix(tag, trackingURLTag) {
		return render(escapeHTML, w, tag)
	}
	var plain bytes.Buffer
	if _, err := render(false, &plain, strings.TrimPrefix(tag, trackingURLTag)); err != nil {
		return 0, err
	}
	return io.WriteString(w, url.QueryEscape(plain.String()))
}

func substituteLinkParameter(link string, loc []int, value string) string {
	query := strings.IndexByte(link, '?')
	fragment := strings.IndexByte(link, '#')
	if query >= 0 && loc[0] > query && (fragment < 0 || loc[0] < fragment) {
		value = url.QueryEscape(value)
	}
	return link[:loc[0]] + value + link[loc[1]:]
}
