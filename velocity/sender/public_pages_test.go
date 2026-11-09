package sender

import (
	"strings"
	"testing"
)

func TestPublicPagesEscapeTextAndHaveNoExternalDependencies(t *testing.T) {
	page := publicPage(`<img src=x onerror=alert(1)>`, `<script>unsafe</script>`, true)
	for _, forbidden := range []string{`<img`, `<script`, `http://`, `https://`, `allow-scripts`} {
		if strings.Contains(page, forbidden) {
			t.Fatalf("unexpected active or external content: %s", forbidden)
		}
	}
	for _, required := range []string{`lang="en"`, `name="viewport"`, `&lt;script&gt;`, `method="post"`, `name="confirm" value="1"`, `<main>`, `min-height:44px`} {
		if !strings.Contains(page, required) {
			t.Fatalf("missing public-page contract: %s", required)
		}
	}
	if strings.Contains(publicPage("Complete", "Saved", false), "<form") {
		t.Fatal("completed state advertises another mutation")
	}
}
