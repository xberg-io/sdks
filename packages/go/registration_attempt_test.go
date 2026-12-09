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

	xberg "github.com/xberg-io/sdks/packages/go"
)

const (
	registrationProject = "8ac4c47d-9f31-4ab9-aabb-ae3d351221f0"
	registrationAttempt = "18eda8d7-24f2-4c57-aaa3-a5ef09bac6f3"
	registrationJob     = "e5067d41-0685-4c57-9704-943e9ee6105e"
	registeredPath      = "/v1/extract/registered"
	attemptsPath        = registeredPath + "/attempts"
	registrationHeader  = "X-Xberg-Registration-Attempt"
	registrationToken   = "original-session-fixture"
)

func registrationBody() xberg.RegisteredDocumentRequest {
	return xberg.RegisteredDocumentRequest{Filename: "proof.txt", MimeType: "text/plain", Data: []byte("proof")}
}

func TestRegisteredExtractionAttemptUsesOriginalSessionAndExactProject(t *testing.T) {
	client := registrationAttemptFixture(t)
	ctx := xberg.WithProProject(context.Background(), "irrelevant-context-project")

	reserved, err := client.ReserveRegisteredExtractionAttempt(ctx, registrationToken, registrationProject)
	if err != nil || reserved.AttemptId.String() != registrationAttempt || reserved.JobId.String() != registrationJob ||
		reserved.Status != xberg.ReceiptStatePending || reserved.DocumentId != nil {
		t.Fatalf("reserve = %#v, %v", reserved, err)
	}
	accepted, err := client.RegisterExtractionDocumentWithAttempt(
		ctx, registrationBody(), reserved.AttemptId.String(), registrationToken, registrationProject,
	)
	if err != nil || accepted.JobId != reserved.JobId {
		t.Fatalf("upload = %#v, %v", accepted, err)
	}
	for _, status := range []xberg.ReceiptState{
		xberg.ReceiptStatePending, xberg.ReceiptStateAccepted, xberg.ReceiptStateAcceptedUnavailable,
	} {
		got, err := client.GetRegisteredExtractionAttempt(ctx, registrationAttempt, registrationToken, registrationProject)
		if err != nil || got.Status != status || got.JobId != reserved.JobId {
			t.Fatalf("receipt = %#v, %v, want %q", got, err, status)
		}
		if status == xberg.ReceiptStatePending && got.DocumentId != nil {
			t.Fatalf("pending receipt unexpectedly confirms a document: %#v", got)
		}
	}
	var missing *xberg.NotFoundError
	if got, err := client.GetRegisteredExtractionAttempt(ctx, registrationAttempt, registrationToken, registrationProject); got != nil ||
		!errors.As(err, &missing) {
		t.Fatalf("missing receipt = %#v, %v, want NotFoundError", got, err)
	}
}

func registrationAttemptFixture(t *testing.T) *xberg.Client {
	t.Helper()
	var lookups atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+registrationToken || r.Header.Get("Cookie") != "" ||
			r.Header.Get("X-Project-ID") != registrationProject || r.URL.RawQuery != "" {
			t.Errorf("incorrect signed project selector or credential on %s %s", r.Method, r.URL)
		}
		if r.URL.Path != registeredPath && r.Header.Get(registrationHeader) != "" {
			t.Error("attempt header leaked onto a receipt request")
		}
		switch r.Method + " " + r.URL.Path {
		case "POST " + attemptsPath:
			if body, err := io.ReadAll(r.Body); err != nil || len(body) != 0 {
				t.Errorf("reserve body = %q, %v", body, err)
			}
			w.WriteHeader(http.StatusCreated)
			writeRegistrationReceipt(w, xberg.ReceiptStatePending)
		case "POST " + registeredPath:
			var body xberg.RegisteredDocumentRequest
			if err := json.NewDecoder(r.Body).Decode(&body); err != nil || body.Filename != "proof.txt" ||
				string(body.Data) != "proof" || r.Header.Get(registrationHeader) != registrationAttempt ||
				r.Header.Get("Idempotency-Key") != "" {
				t.Errorf("unexpected attempt upload: %#v, %v", body, err)
			}
			w.WriteHeader(http.StatusAccepted)
			_, _ = io.WriteString(w, `{"job_id":"`+registrationJob+`","document_id":"`+registrationJob+`"}`)
		case "GET " + attemptsPath + "/" + registrationAttempt:
			switch lookups.Add(1) {
			case 1:
				writeRegistrationReceipt(w, xberg.ReceiptStatePending)
			case 2:
				writeRegistrationReceipt(w, xberg.ReceiptStateAccepted)
			case 3:
				writeRegistrationReceipt(w, xberg.ReceiptStateAcceptedUnavailable)
			default:
				w.WriteHeader(http.StatusNotFound)
				_, _ = io.WriteString(w, `{"error":{"code":"not_found","message":"Document registration attempt not found"}}`)
			}
		default:
			t.Errorf("unexpected registration request: %s %s", r.Method, r.URL)
			w.WriteHeader(http.StatusBadRequest)
		}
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
	return mustClient(t, xberg.WithBaseURL(server.URL), xberg.WithAPIKey("unrelated-project-key"),
		xberg.WithHTTPClient(&http.Client{Jar: jar}))
}

func writeRegistrationReceipt(w http.ResponseWriter, status xberg.ReceiptState) {
	payload := map[string]any{
		"attempt_id": registrationAttempt, "job_id": registrationJob, "status": status, "expires_at": "2030-01-01T00:00:00Z",
	}
	if status != xberg.ReceiptStatePending {
		payload["document_id"] = registrationJob
	}
	_ = json.NewEncoder(w).Encode(payload)
}

func TestRegisteredExtractionAttemptRefusesInvalidCredentialsAndIdentityBeforeHTTP(t *testing.T) {
	ctx := context.Background()
	pro := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(newRefusingServer(t)))
	if _, err := pro.ReserveRegisteredExtractionAttempt(ctx, " ", ""); err == nil || !strings.Contains(err.Error(), "session token") {
		t.Fatalf("blank session = %v", err)
	}
	if _, err := pro.GetRegisteredExtractionAttempt(ctx, "not-a-uuid", registrationToken, ""); err == nil {
		t.Fatal("sent a malformed attempt ID")
	}
	if _, err := pro.RegisterExtractionDocumentWithAttempt(ctx, registrationBody(), "", registrationToken, ""); err == nil {
		t.Fatal("sent an empty attempt ID")
	}
	enterprise := mustClient(t, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithBaseURL(newRefusingServer(t)))
	var tier *xberg.TierError
	if _, err := enterprise.ReserveRegisteredExtractionAttempt(ctx, registrationToken, ""); !errors.As(err, &tier) {
		t.Fatalf("Enterprise reservation = %v, want tier error", err)
	}
}

func TestRegisteredExtractionAttemptWritesDoNotReplayUnconfirmedOutcome(t *testing.T) {
	for _, path := range []string{attemptsPath, registeredPath} {
		t.Run(path, func(t *testing.T) {
			for _, status := range []int{0, http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout} {
				calls := 0
				client := waitClient(t, func(r *http.Request) (*http.Response, error) {
					calls++
					if r.URL.Path != path {
						t.Errorf("unexpected request during recovery: %s", r.URL)
					}
					if status == 0 {
						return nil, io.ErrUnexpectedEOF
					}
					return waitResponse(r, status, `{"error":{"code":"document_registration_unknown","message":"unknown"}}`), nil
				}, xberg.WithTarget(xberg.TargetPro), xberg.WithRetries(2), xberg.WithRetryNonIdempotent(true))
				var err error
				if path == attemptsPath {
					_, err = client.ReserveRegisteredExtractionAttempt(context.Background(), registrationToken, "")
				} else {
					_, err = client.RegisterExtractionDocumentWithAttempt(
						context.Background(), registrationBody(), registrationAttempt, registrationToken, "",
					)
				}
				if err == nil || calls != 1 {
					t.Fatalf("status %d yielded %d calls and %v, want one failed call", status, calls, err)
				}
			}
		})
	}
}

func TestRegisteredExtractionAttemptRejectsMismatchedReceiptAndUnknownStatus(t *testing.T) {
	for name, payload := range map[string]string{
		"wrong attempt": `{"attempt_id":"` + registrationProject + `","job_id":"` + registrationJob +
			`","status":"accepted","expires_at":"2030-01-01T00:00:00Z"}`,
		"unknown status": `{"attempt_id":"` + registrationAttempt + `","job_id":"` + registrationJob +
			`","status":"unknown","expires_at":"2030-01-01T00:00:00Z"}`,
	} {
		t.Run(name, func(t *testing.T) {
			client := waitClient(t, func(r *http.Request) (*http.Response, error) {
				return waitResponse(r, http.StatusOK, payload), nil
			}, xberg.WithTarget(xberg.TargetPro))
			got, err := client.GetRegisteredExtractionAttempt(
				context.Background(), registrationAttempt, registrationToken, registrationProject,
			)
			if got != nil || err == nil || !strings.Contains(err.Error(), "invalid registration attempt receipt") {
				t.Fatalf("malformed receipt = %#v, %v", got, err)
			}
		})
	}
}
