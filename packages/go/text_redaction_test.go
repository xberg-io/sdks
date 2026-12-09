package xberg_test

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/cookiejar"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/google/uuid"
	xberg "github.com/xberg-io/sdks/packages/go"
)

const (
	textRedactionPath   = "/v1/enrich/redact"
	redactionModeHeader = "X-Xberg-Redaction-Mode"
	redactionProjectID  = "d24e14ad-27c0-421d-ba5a-b2c45bb9e651"
)

func TestTextRedactionMethodsSelectAndIsolateCredentials(t *testing.T) {
	var calls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		call := calls.Add(1)
		wantMethod, wantBearer, wantMode, wantProject := http.MethodPost, "Bearer project-key", "", ""
		switch call {
		case 1:
			wantMethod, wantBearer, wantProject = http.MethodGet, "Bearer human-session", redactionProjectID
		case 2:
			wantBearer, wantMode, wantProject = "Bearer human-session", "signed-session", redactionProjectID
		}
		if r.Method != wantMethod || r.URL.Path != textRedactionPath || r.URL.RawQuery != "" ||
			r.Header.Get("Authorization") != wantBearer || r.Header.Get(redactionModeHeader) != wantMode ||
			r.Header.Get("X-Project-ID") != wantProject || r.Header.Get("Cookie") != "" {
			t.Errorf("unexpected request %d: %s %s %v", call, r.Method, r.URL, r.Header)
		}
		if r.Method == http.MethodGet {
			_, _ = io.WriteString(w, `{"available":true}`)
			return
		}
		var payload xberg.RedactTextRequest
		if err := json.NewDecoder(r.Body).Decode(&payload); err != nil || payload.Text != "internal fixture" {
			t.Errorf("unexpected request body: %#v, %v", payload, err)
		}
		_, _ = io.WriteString(w, `{"text":"[REDACTED] fixture","counts":{"total":1,"by_category":{"custom":1}}}`)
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
	client := mustClient(t, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithBaseURL(server.URL),
		xberg.WithAPIKey("project-key"), xberg.WithHTTPClient(&http.Client{Jar: jar}))

	ctx := xberg.WithProProject(context.Background(), "irrelevant-pro-project")
	capabilities, err := client.GetTextRedactionCapabilities(ctx, "human-session", redactionProjectID)
	if err != nil || !capabilities.Available {
		t.Fatalf("capabilities = %#v, %v", capabilities, err)
	}
	body := xberg.RedactTextRequest{Text: "internal fixture"}
	for _, opts := range []*xberg.TextRedactionOptions{
		{SessionToken: "human-session", ProjectID: redactionProjectID}, nil,
	} {
		result, err := client.RedactText(ctx, body, opts)
		if err != nil || result.Text != "[REDACTED] fixture" || result.Counts.Total != 1 {
			t.Fatalf("redaction = %#v, %v", result, err)
		}
	}
	if calls.Load() != 3 {
		t.Fatalf("requests = %d, want 3", calls.Load())
	}
}

func TestTextRedactionRejectsWrongTierAndBlankSignedCapability(t *testing.T) {
	ctx := context.Background()
	pro := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(newRefusingServer(t)))
	var tierErr *xberg.TierError
	if _, err := pro.RedactText(ctx, xberg.RedactTextRequest{}, nil); !errors.As(err, &tierErr) {
		t.Fatalf("Pro redaction returned %v, want tier error", err)
	}
	enterprise := mustClient(t, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithBaseURL(newRefusingServer(t)))
	if _, err := enterprise.GetTextRedactionCapabilities(ctx, " ", ""); err == nil || !strings.Contains(err.Error(), "session token") {
		t.Fatalf("redaction capability with blank bearer returned %v", err)
	}
}

func TestRebindSessionProjectUsesExplicitBackendBearer(t *testing.T) {
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/auth/profile" {
			if r.Header.Get("Authorization") != "Bearer configured-session" {
				t.Errorf("configured backend bearer changed: %v", r.Header)
			}
			_, _ = io.WriteString(w, `{}`)
			return
		}
		if r.Method != http.MethodPost || r.URL.Path != "/auth/session/project" ||
			r.Header.Get("Authorization") != "Bearer original-session" {
			t.Errorf("unexpected rebind request: %s %s %v", r.Method, r.URL, r.Header)
		}
		var body xberg.RebindProjectRequest
		if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.ProjectId.String() != redactionProjectID {
			t.Errorf("rebind request = %#v, %v", body, err)
		}
		_, _ = io.WriteString(w, `{"token":"replacement-session","expires_at":1796864400}`)
	}))
	t.Cleanup(backend.Close)
	client := mustClient(t, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithBaseURL(newRefusingServer(t)),
		xberg.WithControlPlaneBaseURL(backend.URL), xberg.WithControlPlaneToken("configured-session"))
	ctx := context.Background()
	body := xberg.RebindProjectRequest{ProjectId: uuid.MustParse(redactionProjectID)}
	result, err := client.RebindSessionProject(ctx, body, "original-session")
	if err != nil || result.Token != "replacement-session" || result.ExpiresAt != 1796864400 {
		t.Fatalf("rebind = %#v, %v", result, err)
	}
	if _, err := client.GetUserProfile(ctx); err != nil {
		t.Fatalf("existing backend credential: %v", err)
	}
}

func TestTextRedactionAndSessionRebindPreserveAmbiguousWriteFailures(t *testing.T) {
	for _, test := range []struct {
		name string
		call func(*xberg.Client) error
	}{
		{name: "key redaction", call: func(client *xberg.Client) error {
			_, err := client.RedactText(context.Background(), xberg.RedactTextRequest{Text: "fixture"}, nil)
			return err
		}},
		{name: "signed redaction", call: func(client *xberg.Client) error {
			_, err := client.RedactText(context.Background(), xberg.RedactTextRequest{Text: "fixture"},
				&xberg.TextRedactionOptions{SessionToken: "human-session"})
			return err
		}},
		{name: "session rebind", call: func(client *xberg.Client) error {
			_, err := client.RebindSessionProject(context.Background(),
				xberg.RebindProjectRequest{ProjectId: uuid.MustParse(redactionProjectID)}, "human-session")
			return err
		}},
	} {
		t.Run(test.name, func(t *testing.T) {
			var attempts int
			client := waitClient(t, func(_ *http.Request) (*http.Response, error) {
				attempts++
				return nil, io.ErrUnexpectedEOF
			}, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithRetries(2),
				xberg.WithRetryNonIdempotent(true), xberg.WithControlPlaneBaseURL("https://control.example.test"))
			var transport *xberg.ConnectionError
			if err := test.call(client); !errors.As(err, &transport) || attempts != 1 {
				t.Fatalf("ambiguous response lost after %d attempts, error = %v", attempts, err)
			}
		})
	}
}
