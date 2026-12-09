package xberg_test

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"slices"
	"strings"
	"sync"
	"testing"
	"testing/synctest"
	"time"

	xberg "github.com/xberg-io/sdks/packages/go"
)

const jobStatusPath = "/v1/jobs/status"

type statusRequestFixture struct {
	JobIDs    []string `json:"job_ids"`
	ProjectID string   `json:"project_id"`
}

func waitResponse(request *http.Request, status int, body string) *http.Response {
	return &http.Response{
		StatusCode: status,
		Header:     make(http.Header),
		Body:       io.NopCloser(strings.NewReader(body)),
		Request:    request,
	}
}

func waitClient(t *testing.T, transport jobPollTransport, opts ...xberg.Option) *xberg.Client {
	t.Helper()
	var requests sync.Mutex
	serialized := jobPollTransport(func(request *http.Request) (*http.Response, error) {
		requests.Lock()
		defer requests.Unlock()
		return transport(request)
	})
	return mustClient(t, append([]xberg.Option{
		xberg.WithBaseURL("https://example.test"),
		xberg.WithHTTPClient(&http.Client{Transport: serialized}),
	}, opts...)...)
}

func TestWaitForJobsChunksAndOnlyRePollsActiveJobs(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ids := make([]string, 101)
		for index := range ids {
			ids[index] = fmt.Sprintf("550e8400-e29b-41d4-a716-%012d", index)
		}
		input := slices.Concat(ids[:1], ids[:1], ids[1:], ids[100:])
		polls := [][]string{ids[:100], ids[100:], ids[100:]}
		var numPolls int
		reads := make(map[string]int)
		client := waitClient(t, func(r *http.Request) (*http.Response, error) {
			if r.Method == http.MethodGet && strings.HasPrefix(r.URL.Path, "/v1/jobs/") {
				if r.URL.Query().Get("project_id") != scopeProjectID {
					t.Errorf("missing project on detail read: %s", r.URL)
				}
				id := strings.TrimPrefix(r.URL.Path, "/v1/jobs/")
				reads[id]++
				return waitResponse(r, http.StatusOK, jobBody(id, "fixture.txt", "completed")), nil
			}
			if r.Method != http.MethodPost || r.URL.Path != jobStatusPath || r.URL.RawQuery != "" {
				return nil, fmt.Errorf("unexpected request %s %s", r.Method, r.URL)
			}
			var req statusRequestFixture
			if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
				return nil, err
			}
			if numPolls >= len(polls) || !slices.Equal(req.JobIDs, polls[numPolls]) || req.ProjectID != scopeProjectID {
				return nil, fmt.Errorf("unexpected poll %d: %+v", numPolls, req)
			}
			status := "completed"
			if numPolls == 1 {
				status = "processing"
			}
			numPolls++
			jobs := make([]map[string]string, 0, len(req.JobIDs))
			for _, id := range req.JobIDs {
				jobs = append(jobs, map[string]string{"id": id, "status": status})
			}
			body, err := json.Marshal(map[string]any{"jobs": jobs})
			if err != nil {
				return nil, err
			}
			return waitResponse(r, http.StatusOK, string(body)), nil
		}, xberg.WithTarget(xberg.TargetPro))
		ctx := xberg.WithProProject(context.Background(), scopeProjectID)
		results, err := client.WaitForJobs(ctx, input, nil)
		if err != nil || len(results) != len(input) || numPolls != len(polls) {
			t.Fatalf("WaitForJobs count=%d, polls=%d, err=%v", len(results), numPolls, err)
		}
		for index, job := range results {
			if job == nil || job.Id.String() != input[index] || reads[input[index]] != 1 {
				t.Fatalf("result %d=%v, reads for ID=%d", index, job, reads[input[index]])
			}
		}
	})
}

func TestWaitForJobsLegacyFallbackRequiresRouterError(t *testing.T) {
	for _, tc := range []struct {
		name      string
		code      string
		message   string
		status    int
		wantReads int
	}{
		{name: "unknown route", code: "not_found", message: "Not Found", status: http.StatusNotFound, wantReads: 2},
		{name: "method", code: "method_not_allowed", message: "Method Not Allowed", status: http.StatusMethodNotAllowed, wantReads: 2},
		{name: "application 404", code: "not_found", message: "project not found", status: http.StatusNotFound},
		{name: "proxy 405", status: http.StatusMethodNotAllowed},
		{name: "authorization", code: "forbidden", message: "Forbidden", status: http.StatusForbidden},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				var posts int
				var reads []time.Time
				client := waitClient(t, func(r *http.Request) (*http.Response, error) {
					if r.Method == http.MethodPost && r.URL.Path == jobStatusPath {
						posts++
						body := fmt.Sprintf(`{"error":{"code":%q,"message":%q}}`, tc.code, tc.message)
						return waitResponse(r, tc.status, body), nil
					}
					reads = append(reads, time.Now())
					id := strings.TrimPrefix(r.URL.Path, "/v1/jobs/")
					return waitResponse(r, http.StatusOK, jobBody(id, "fixture.txt", "completed")), nil
				})
				_, err := client.WaitForJobs(context.Background(), []string{extractJobA, extractJobB}, nil)
				if posts != 1 || len(reads) != tc.wantReads {
					t.Fatalf("got %d POSTs and %d GETs, err=%v", posts, len(reads), err)
				}
				if tc.wantReads == 0 {
					var base *xberg.XbergError
					if !errors.As(err, &base) || base.Status != tc.status {
						t.Fatalf("expected HTTP %d error, got %v", tc.status, err)
					}
				} else if err != nil || reads[1].Sub(reads[0]) < 200*time.Millisecond {
					t.Fatalf("expected paced fallback, reads=%v err=%v", reads, err)
				}
			})
		})
	}
}

func TestWaitForJobsNullStatusReturnsNotFoundWithoutFallback(t *testing.T) {
	var posts int
	client := waitClient(t, func(r *http.Request) (*http.Response, error) {
		if r.Method != http.MethodPost || r.URL.Path != jobStatusPath {
			return nil, fmt.Errorf("unexpected request %s %s", r.Method, r.URL)
		}
		posts++
		body := fmt.Sprintf(`{"jobs":[{"id":%q,"status":null}]}`, jobUUID)
		return waitResponse(r, http.StatusOK, body), nil
	})
	_, err := client.WaitForJobs(context.Background(), []string{jobUUID}, nil)
	var missing *xberg.NotFoundError
	if posts != 1 || !errors.As(err, &missing) || missing.Status != http.StatusNotFound ||
		missing.Code != "job_not_found" || missing.Message != "Job not found: "+jobUUID {
		t.Fatalf("expected NotFoundError after a batch POST, posts=%d err=%v", posts, err)
	}
}

func TestWaitForJobsUsesOneCooldownAndHonorsDeadlines(t *testing.T) {
	for _, tc := range []struct {
		name        string
		waitTimeout time.Duration
		deadline    time.Duration
		wantCalls   int
	}{
		{name: "retry follows 45 second hint", waitTimeout: time.Minute, wantCalls: 2},
		{name: "caller deadline preempts cooldown", waitTimeout: time.Minute, deadline: 3 * time.Second, wantCalls: 1},
		{name: "wait timeout preempts cooldown", waitTimeout: 3 * time.Second, wantCalls: 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				var posts []time.Time
				var reads int
				client := waitClient(t, func(r *http.Request) (*http.Response, error) {
					if r.Method == http.MethodPost && r.URL.Path == jobStatusPath {
						posts = append(posts, time.Now())
						if len(posts) == 1 {
							response := waitResponse(r, http.StatusTooManyRequests, `{"error":"slow down"}`)
							response.Header.Set("Retry-After", "45")
							return response, nil
						}
						body := fmt.Sprintf(`{"jobs":[{"id":%q,"status":"completed"},{"id":%q,"status":"completed"}]}`, extractJobA, extractJobB)
						return waitResponse(r, http.StatusOK, body), nil
					}
					reads++
					id := strings.TrimPrefix(r.URL.Path, "/v1/jobs/")
					return waitResponse(r, http.StatusOK, jobBody(id, "fixture.txt", "completed")), nil
				})
				ctx := context.Background()
				if tc.deadline > 0 {
					deadlineCtx, cancel := context.WithTimeout(ctx, tc.deadline)
					defer cancel()
					ctx = deadlineCtx
				}
				_, err := client.WaitForJobs(ctx, []string{extractJobA, extractJobB}, &xberg.WaitOptions{Timeout: tc.waitTimeout})
				if len(posts) != tc.wantCalls {
					t.Fatalf("got %d polls, want %d, err=%v", len(posts), tc.wantCalls, err)
				}
				switch {
				case tc.wantCalls == 2:
					if elapsed := posts[1].Sub(posts[0]); elapsed < 45*time.Second || elapsed > 46*time.Second || err != nil || reads != 2 {
						t.Fatalf("elapsed=%v, reads=%d, err=%v", elapsed, reads, err)
					}
				case tc.deadline > 0:
					if !errors.Is(err, context.DeadlineExceeded) || reads != 0 {
						t.Fatalf("expected caller deadline, got %v and %d GETs", err, reads)
					}
				default:
					var timeout *xberg.TimeoutError
					if !errors.As(err, &timeout) || timeout.JobID != extractJobA || timeout.Elapsed != tc.waitTimeout || reads != 0 {
						t.Fatalf("expected typed wait timeout, got %v and %d GETs", err, reads)
					}
				}
			})
		})
	}
}

func retryFixtureBody(r *http.Request) (string, error) {
	if r.Body == nil {
		return "", nil
	}
	body, err := io.ReadAll(r.Body)
	return string(body), err
}

func TestBatchAndCancelRetrySafelyWithoutReplayingDirectExtraction(t *testing.T) {
	file := func() xberg.FileSource {
		return xberg.FileSource{Name: "fixture.txt", Reader: strings.NewReader("text")}
	}
	cases := []struct {
		name      string
		path      string
		call      func(*xberg.Client) error
		wantCalls int
	}{
		{name: "batch status", path: jobStatusPath, wantCalls: 2, call: func(c *xberg.Client) error {
			_, err := c.WaitForJobs(context.Background(), []string{jobUUID}, nil)
			return err
		}},
		{name: "cancel", path: "/v1/jobs/" + jobUUID, wantCalls: 2, call: func(c *xberg.Client) error {
			return c.CancelJob(context.Background(), jobUUID)
		}},
		{name: "direct", path: "/v1/extract", wantCalls: 1, call: func(c *xberg.Client) error {
			_, err := c.Extract(context.Background(), file(), nil)
			return err
		}},
		{name: "registered", path: "/v1/extract/registered", wantCalls: 1, call: func(c *xberg.Client) error {
			_, err := c.RegisterExtractionDocument(context.Background(), xberg.RegisteredDocumentRequest{})
			return err
		}},
		{name: "keyed", path: "/v1/extract/keyed", wantCalls: 2, call: func(c *xberg.Client) error {
			_, err := c.ExtractKeyed(context.Background(), "test-key", []xberg.FileSource{file()}, nil)
			return err
		}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				var calls int
				var initialBody string
				client := waitClient(t, func(r *http.Request) (*http.Response, error) {
					if r.Method == http.MethodGet {
						return waitResponse(r, http.StatusOK, jobBody(jobUUID, "fixture.txt", "completed")), nil
					}
					if r.URL.Path != tc.path {
						return nil, fmt.Errorf("unexpected request %s %s", r.Method, r.URL.Path)
					}
					body, err := retryFixtureBody(r)
					if err != nil {
						return nil, err
					}
					calls++
					if calls == 1 {
						initialBody = body
						return nil, io.ErrUnexpectedEOF
					}
					if body != initialBody {
						t.Error("retry changed request body")
					}
					switch tc.path {
					case jobStatusPath:
						return waitResponse(r, http.StatusOK, fmt.Sprintf(`{"jobs":[{"id":%q,"status":"completed"}]}`, jobUUID)), nil
					case "/v1/extract/keyed":
						return waitResponse(r, http.StatusAccepted, fmt.Sprintf(`{"job_ids":[%q]}`, jobUUID)), nil
					default:
						return waitResponse(r, http.StatusNoContent, ""), nil
					}
				}, xberg.WithRetries(1), xberg.WithTarget(xberg.TargetPro))
				err := tc.call(client)
				if calls != tc.wantCalls {
					t.Fatalf("attempts=%d, want %d, err=%v", calls, tc.wantCalls, err)
				}
				if tc.wantCalls == 1 {
					var connection *xberg.ConnectionError
					if !errors.As(err, &connection) {
						t.Fatalf("expected ConnectionError, got %v", err)
					}
				} else if err != nil {
					t.Fatal(err)
				}
			})
		})
	}
}

func TestWaitForJobTimeoutDuringRetryAfter(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		var calls int
		client := waitClient(t, func(r *http.Request) (*http.Response, error) {
			calls++
			response := waitResponse(r, http.StatusServiceUnavailable, `{"error":"unavailable"}`)
			response.Header.Set("Retry-After", "45")
			return response, nil
		}, xberg.WithRetries(1))
		_, err := client.WaitForJob(context.Background(), jobUUID, &xberg.WaitOptions{Timeout: time.Second})
		var timeout *xberg.TimeoutError
		if calls != 1 || !errors.As(err, &timeout) || timeout.JobID != jobUUID || timeout.Elapsed != time.Second {
			t.Fatalf("expected typed wait timeout after one GET, got %v and %d GETs", err, calls)
		}
	})
}

func TestWaitForJobsReturnsEarlierResultsAndTerminalFailureDetail(t *testing.T) {
	var detailReads []string
	client := waitClient(t, func(r *http.Request) (*http.Response, error) {
		if r.Method == http.MethodPost && r.URL.Path == jobStatusPath {
			body := fmt.Sprintf(`{"jobs":[{"id":%q,"status":"partial_success"},{"id":%q,"status":"failed"}]}`, extractJobA, extractJobB)
			return waitResponse(r, http.StatusOK, body), nil
		}
		id := strings.TrimPrefix(r.URL.Path, "/v1/jobs/")
		detailReads = append(detailReads, id)
		if id == extractJobA {
			return waitResponse(r, http.StatusOK, jobBody(id, "first.txt", "partial_success")), nil
		}
		body := fmt.Sprintf(`{"id":%q,"filename":"second.txt","status":"failed","result":{"content":"fixture failed"}}`, id)
		return waitResponse(r, http.StatusOK, body), nil
	})
	results, err := client.WaitForJobs(context.Background(), []string{extractJobA, extractJobA, extractJobB}, nil)
	if err == nil || !strings.Contains(err.Error(), "fixture failed") || !slices.Equal(detailReads, []string{extractJobA, extractJobB}) {
		t.Fatalf("detail reads=%v err=%v", detailReads, err)
	}
	if len(results) != 3 || results[0] == nil || results[1] == nil || results[2] != nil ||
		results[0].Status != xberg.JobStatusPartialSuccess || results[1].Status != xberg.JobStatusPartialSuccess {
		t.Fatalf("got %#v, want partial success in the first two slots", results)
	}
}

func TestWaitForJobsRetriesRateLimitedTerminalMetadataByDefault(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		var posts int
		var metadata []time.Time
		client := waitClient(t, func(r *http.Request) (*http.Response, error) {
			if r.Method == http.MethodPost && r.URL.Path == jobStatusPath {
				posts++
				body := fmt.Sprintf(`{"jobs":[{"id":%q,"status":"completed"}]}`, jobUUID)
				return waitResponse(r, http.StatusOK, body), nil
			}
			metadata = append(metadata, time.Now())
			if len(metadata) == 1 {
				response := waitResponse(r, http.StatusTooManyRequests, `{"error":"slow down"}`)
				response.Header.Set("Retry-After", "1")
				return response, nil
			}
			return waitResponse(r, http.StatusOK, jobBody(jobUUID, "fixture.txt", "completed")), nil
		})
		_, err := client.WaitForJobs(context.Background(), []string{jobUUID}, nil)
		if posts != 1 || len(metadata) != 2 || metadata[1].Sub(metadata[0]) < time.Second || err != nil {
			t.Fatalf("posts=%d reads=%v err=%v", posts, metadata, err)
		}
	})
}

func TestCancelJobRetriesRateLimitsWithinOperationDeadline(t *testing.T) {
	for _, tc := range []struct {
		name      string
		hint      string
		wantCalls int
	}{
		{name: "short hint", hint: "1", wantCalls: 2},
		{name: "hint exceeds operation timeout", hint: "45", wantCalls: 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				var calls []time.Time
				client := waitClient(t, func(r *http.Request) (*http.Response, error) {
					if r.Method != http.MethodDelete {
						return nil, fmt.Errorf("unexpected request %s %s", r.Method, r.URL)
					}
					calls = append(calls, time.Now())
					if len(calls) == 1 {
						response := waitResponse(r, http.StatusTooManyRequests, `{"error":"slow down"}`)
						response.Header.Set("Retry-After", tc.hint)
						return response, nil
					}
					return waitResponse(r, http.StatusNoContent, ""), nil
				}, xberg.WithTimeout(3*time.Second))
				err := client.CancelJob(context.Background(), jobUUID)
				if len(calls) != tc.wantCalls {
					t.Fatalf("calls=%d, want %d, err=%v", len(calls), tc.wantCalls, err)
				}
				if tc.wantCalls == 1 {
					if !errors.Is(err, context.DeadlineExceeded) || time.Since(calls[0]) != 3*time.Second {
						t.Fatalf("want operation deadline, got %v after %v", err, time.Since(calls[0]))
					}
				} else if err != nil || calls[1].Sub(calls[0]) < time.Second {
					t.Fatalf("calls=%v err=%v", calls, err)
				}
			})
		})
	}
}
