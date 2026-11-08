package sender

import (
	"bytes"
	lru "github.com/hashicorp/golang-lru/v2"
	"github.com/valyala/fasttemplate"
	"html"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

func TestTrackedRedirectPreservesQueryParameterValues(t *testing.T) {
	oldTrace := trace
	trace = log.New(io.Discard, "", 0)
	t.Cleanup(func() { trace = oldTrace })
	cache, err := lru.NewARC[string, string](8)
	if err != nil {
		t.Fatal(err)
	}
	cache.Add("owned-link", "https://destination.fixture.invalid/resource?email={{Email}}&kept=1#details")
	handler := &eventHandler{linkCache: cache}
	for _, value := range []string{"phil@example.test", "phil+tag@example.test", "A & B + café?#/%=x", "{{another}}", "line1\r\nline2"} {
		t.Run(value, func(t *testing.T) {
			query := url.Values{"t": {"click"}, "c": {"test"}, "u": {"owned-fixture"}, "l": {"owned-link"}, "p": {value}}
			request := httptest.NewRequest(http.MethodGet, "http://tracking.fixture.invalid/l?"+query.Encode(), nil)
			response := httptest.NewRecorder()
			handler.ServeHTTP(response, request)
			if response.Code != http.StatusMovedPermanently {
				t.Fatalf("status %d", response.Code)
			}
			destination, err := url.Parse(response.Header().Get("Location"))
			if err != nil {
				t.Fatal(err)
			}
			if destination.Query().Get("email") != value || destination.Query().Get("kept") != "1" || destination.Fragment != "details" || len(destination.Query()) != 2 {
				t.Fatalf("redirect changed an encoded query parameter: got %q, wanted %q", destination.Query().Get("email"), value)
			}
		})
	}
}

func TestTrackingTemplateParametersRoundTrip(t *testing.T) {
	template := "<a href=\"{{!!webroot}}/l?t=click&p={{Email}}&amp;p={{First Name,Default value}}\">Hello {{First Name}}</a><a href=\"https://unrelated.invalid/?p={{Email}}\">other</a>"
	transformed := encodeTrackingParameters(template)
	if strings.Count(transformed, "{{!!url:") != 2 || !strings.Contains(transformed, "https://unrelated.invalid/?p={{Email}}") {
		t.Fatal("unexpected template rewrite")
	}
	if encodeTrackingParameters(transformed) != transformed {
		t.Fatal("rewrite is not idempotent")
	}
	values := map[string]string{"Email": "phil+tag@example.test", "First Name,Default value": "A & B + café?#/%=x", "First Name": "<ordinary & text>", "!!webroot": "https://tracking.fixture.invalid"}
	var output bytes.Buffer
	_, err := fasttemplate.New(transformed, "{{", "}}").ExecuteFunc(&output, func(w io.Writer, tag string) (int, error) {
		return writeTrackingTemplateValue(true, w, tag, func(escape bool, dst io.Writer, key string) (int, error) {
			value := values[key]
			if escape {
				value = html.EscapeString(value)
			}
			return io.WriteString(dst, value)
		})
	})
	if err != nil {
		t.Fatal(err)
	}
	rendered := html.UnescapeString(output.String())
	href := strings.Split(strings.Split(rendered, "href=\"")[1], "\"")[0]
	parsed, err := url.Parse(href)
	if err != nil {
		t.Fatal(err)
	}
	got := parsed.Query()["p"]
	if len(got) != 2 || got[0] != values["Email"] || got[1] != values["First Name,Default value"] {
		t.Fatalf("parameters changed: %q", got)
	}
	if !strings.Contains(output.String(), html.EscapeString(values["First Name"])) {
		t.Fatal("ordinary HTML escaping changed")
	}
}

func TestTrackingParameterRenderingIsSinglePass(t *testing.T) {
	for _, value := range []string{"{{another}}", "!!url:Email", "line1\r\nline2", "A & B + café?#/%=x"} {
		var out bytes.Buffer
		calls := 0
		_, err := writeTrackingTemplateValue(true, &out, trackingURLTag+"Email", func(escape bool, w io.Writer, key string) (int, error) {
			calls++
			if escape || key != "Email" {
				t.Fatal("incorrect plain renderer call")
			}
			return io.WriteString(w, value)
		})
		if err != nil || calls != 1 {
			t.Fatal("parameter renderer must be called exactly once")
		}
		decoded, err := url.QueryUnescape(out.String())
		if err != nil || decoded != value {
			t.Fatal("parameter changed")
		}
	}
}

func TestLinkParameterComponentCompatibility(t *testing.T) {
	cases := []struct{ link, value, want string }{
		{"https://fixture.invalid/{{Path}}?kept=1", "folder/file", "https://fixture.invalid/folder/file?kept=1"},
		{"{{URL}}", "https://destination.invalid/path?x=1", "https://destination.invalid/path?x=1"},
		{"https://fixture.invalid/?name={{Name}}#details", "A&B", "https://fixture.invalid/?name=A%26B#details"},
		{"https://fixture.invalid/?x=1#{{Fragment}}", "part/two", "https://fixture.invalid/?x=1#part/two"},
	}
	for _, c := range cases {
		if got := substituteLinkParameter(c.link, paramre.FindStringIndex(c.link), c.value); got != c.want {
			t.Fatalf("got %q want %q", got, c.want)
		}
	}
}
