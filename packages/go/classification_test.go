package xberg_test

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/cookiejar"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"

	xberg "github.com/xberg-io/sdks/packages/go"
)

func TestClassificationCapabilitiesUsesExplicitProSession(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet || r.URL.Path != "/v1/enrich/classification-capabilities" ||
			r.URL.RawQuery != "" || r.Header.Get("X-Project-ID") != redactionProjectID ||
			r.Header.Get("Authorization") != "Bearer classification-session" || r.Header.Get("Cookie") != "" {
			t.Errorf("unexpected classification capability request: %s %s %v", r.Method, r.URL, r.Header)
		}
		_, _ = io.WriteString(w, `{"providers":["ollama","vllm"]}`)
	}))
	t.Cleanup(server.Close)
	jar, err := cookiejar.New(nil)
	if err != nil {
		t.Fatal(err)
	}
	origin, err := url.Parse(server.URL)
	if err != nil {
		t.Fatal(err)
	}
	jar.SetCookies(origin, []*http.Cookie{{Name: "ambient", Value: "test-cookie"}})
	client := mustClient(t, xberg.WithBaseURL(server.URL), xberg.WithAPIKey("project-key"),
		xberg.WithHTTPClient(&http.Client{Jar: jar}))
	ctx := xberg.WithProProject(context.Background(), "old-context-project")
	got, err := client.GetClassificationCapabilities(ctx, "classification-session", redactionProjectID)
	if err != nil || len(got.Providers) != 2 || got.Providers[0] != xberg.ClassificationCapabilitiesProvidersOllama ||
		got.Providers[1] != xberg.ClassificationCapabilitiesProvidersVllm {
		t.Fatalf("classification capabilities = %#v, %v", got, err)
	}
}

func TestClassificationCapabilitiesRejectsBlankSessionAndKnownWrongTier(t *testing.T) {
	ctx := context.Background()
	pro := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(newRefusingServer(t)))
	if _, err := pro.GetClassificationCapabilities(ctx, " ", ""); err == nil || !strings.Contains(err.Error(), "session token") {
		t.Fatalf("classification with blank bearer returned %v", err)
	}
	enterprise := mustClient(t, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithBaseURL(newRefusingServer(t)))
	var tier *xberg.TierError
	if _, err := enterprise.GetClassificationCapabilities(ctx, "classification-session", ""); !errors.As(err, &tier) {
		t.Fatalf("Enterprise classification capability returned %v, want tier error", err)
	}
}
