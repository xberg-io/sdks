package xberg_test

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"slices"
	"strings"
	"sync"
	"testing"

	xberg "github.com/xberg-io/sdks/packages/go"
)

const (
	lexicalCollection = "33333333-3333-4333-8333-333333333333"
	lexicalJob        = "01ARZ3NDEKTSV4RRFFQ69G5FAV"
	lexicalProject    = "11111111-1111-4111-8111-111111111111"
)

type lexicalRecorder struct {
	mu       sync.Mutex
	statuses []int
	requests []string
	projects []string
}

func (r *lexicalRecorder) client(t *testing.T, body string, opts ...xberg.Option) *xberg.Client {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, req *http.Request) {
		payload, _ := io.ReadAll(req.Body)
		r.mu.Lock()
		defer r.mu.Unlock()
		r.requests = append(r.requests, strings.TrimSpace(req.Method+" "+req.URL.Path+" "+string(payload)))
		r.projects = append(r.projects, req.Header.Get("X-Project-ID"))
		status := http.StatusOK
		if len(r.statuses) > 0 {
			status, r.statuses = r.statuses[0], r.statuses[1:]
		}
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(status)
		_, _ = io.WriteString(w, body)
	}))
	t.Cleanup(server.Close)
	client, err := xberg.New(append([]xberg.Option{xberg.WithAPIKey("key"), xberg.WithBaseURL(server.URL)}, opts...)...)
	if err != nil {
		t.Fatal(err)
	}
	return client
}

func TestLexicalIntakeSubmitsAndPolls(t *testing.T) {
	for _, target := range []xberg.Target{xberg.TargetEnterprise, xberg.TargetPro} {
		recorder := &lexicalRecorder{statuses: []int{http.StatusAccepted}}
		body := `{"job_id":"` + lexicalJob + `","status":"pending","kind":"ingest","state":"completed",` +
			`"document_id":"` + lexicalProject + `","poll":"/p","created_at":"2026-12-22T00:00:00Z"}`
		client := recorder.client(t, body, xberg.WithTarget(target))
		ctx := xberg.WithProProject(context.Background(), lexicalProject)

		accepted, err := client.CreateRagLexicalDocument(ctx, lexicalCollection,
			xberg.LexicalDocumentSubmission{JobId: lexicalJob, Text: "hello"})
		if err != nil || accepted.JobId != lexicalJob {
			t.Fatalf("%s: accepted = %+v, err = %v", target, accepted, err)
		}
		job, err := client.GetRagLexicalJob(ctx, accepted.JobId)
		if err != nil || job.State != "completed" {
			t.Fatalf("%s: job = %+v, err = %v", target, job, err)
		}
		want := []string{
			"POST /v1/rag/lexical-collections/" + lexicalCollection + `/documents {"job_id":"` + lexicalJob + `","text":"hello"}`,
			"GET /v1/rag/lexical-jobs/" + lexicalJob,
		}
		if !slices.Equal(recorder.requests, want) {
			t.Fatalf("%s: requests = %q", target, recorder.requests)
		}
		project := ""
		if target == xberg.TargetPro {
			project = lexicalProject
		}
		if !slices.Equal(recorder.projects, []string{project, project}) {
			t.Fatalf("%s: projects = %q", target, recorder.projects)
		}
	}
}

func TestLexicalSubmitIsReplayedAfterAnUnconfirmedRegistration(t *testing.T) {
	recorder := &lexicalRecorder{statuses: []int{http.StatusServiceUnavailable, http.StatusAccepted}}
	client := recorder.client(t, `{}`, xberg.WithRetries(1))
	_, err := client.CreateRagLexicalDocument(context.Background(), lexicalCollection,
		xberg.LexicalDocumentSubmission{JobId: lexicalJob, Text: "hello"})
	if err != nil || len(recorder.requests) != 2 {
		t.Fatalf("requests = %d, err = %v", len(recorder.requests), err)
	}
}

func TestFailedJobReportsTheServerReasonAsAnXbergError(t *testing.T) {
	const jobID = "22222222-2222-4222-8222-222222222222"
	recorder := &lexicalRecorder{}
	client := recorder.client(t, `{"job_type":"extraction","id":"`+jobID+`","status":"failed",`+
		`"filename":"a.pdf","mime_type":"application/pdf","created_at":"2026-12-22T00:00:00Z","error":"no text"}`)
	_, err := client.WaitForJob(context.Background(), jobID, nil)
	var base *xberg.XbergError
	if !errors.As(err, &base) {
		t.Fatalf("errors.As(*XbergError) failed for %v", err)
	}
	if base.Message != "job "+jobID+" failed: no text" {
		t.Fatalf("message = %q", base.Message)
	}
	var job map[string]any
	if json.Unmarshal(base.Body, &job) != nil || job["error"] != "no text" {
		t.Fatalf("body = %s", base.Body)
	}
}

func TestWebhookRefusesAnEmptySecret(t *testing.T) {
	err := xberg.VerifyWebhookSignature(nil, "t=1,v1=00", []byte("{}"))
	if !errors.Is(err, xberg.ErrWebhookMissingSecret) {
		t.Fatalf("err = %v, want ErrWebhookMissingSecret", err)
	}
}
