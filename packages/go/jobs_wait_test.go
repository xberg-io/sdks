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
	"sync/atomic"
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
		const fixtureKey = "fixture-pro-job-key"
		client := waitClient(t, func(r *http.Request) (*http.Response, error) {
			if !slices.Equal(r.Header.Values("Authorization"), []string{"Bearer " + fixtureKey}) {
				t.Errorf("%s %s did not carry the configured bearer", r.Method, r.URL.Path)
			}
			if len(r.Header.Values("X-Project-ID")) != 0 {
				t.Errorf("%s %s unexpectedly sent an X-Project-ID header", r.Method, r.URL.Path)
			}
			if r.Method == http.MethodGet && strings.HasPrefix(r.URL.Path, "/v1/jobs/") {
				if r.URL.RawQuery != "project_id="+scopeProjectID {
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
		}, xberg.WithTarget(xberg.TargetPro), xberg.WithAPIKey(fixtureKey))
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
		{name: "authentication", code: "unauthorized", message: "Unauthorized", status: http.StatusUnauthorized},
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
				}, xberg.WithTarget(xberg.TargetPro))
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

func TestEnterpriseWaitForJobsBatchesAndCancelJobDeletes(t *testing.T) {
	for _, tc := range []struct {
		name    string
		options []xberg.Option
	}{
		{name: "explicit Enterprise target", options: []xberg.Option{xberg.WithTarget(xberg.TargetEnterprise)}},
		{name: "target unset"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				var calls []string
				client := waitClient(t, func(r *http.Request) (*http.Response, error) {
					switch {
					case r.Method == http.MethodPost && r.URL.Path == jobStatusPath:
						var body statusRequestFixture
						if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
							return nil, err
						}
						calls = append(calls, "POST "+strings.Join(body.JobIDs, ","))
						rows := make([]string, len(body.JobIDs))
						for index, id := range body.JobIDs {
							rows[index] = fmt.Sprintf(`{"id":%q,"status":"completed"}`, id)
						}
						return waitResponse(r, http.StatusOK, `{"jobs":[`+strings.Join(rows, ",")+`]}`), nil
					case r.Method == http.MethodGet:
						id := strings.TrimPrefix(r.URL.Path, "/v1/jobs/")
						calls = append(calls, "GET "+id)
						return waitResponse(r, http.StatusOK, jobBody(id, "fixture.txt", "completed")), nil
					case r.Method == http.MethodDelete:
						calls = append(calls, "DELETE "+strings.TrimPrefix(r.URL.Path, "/v1/jobs/"))
						return waitResponse(r, http.StatusNoContent, ""), nil
					}
					return nil, fmt.Errorf("unexpected request %s %s", r.Method, r.URL)
				}, tc.options...)
				jobs, err := client.WaitForJobs(context.Background(), []string{extractJobA, extractJobB}, nil)
				if err != nil || len(jobs) != 2 {
					t.Fatalf("WaitForJobs = %v, %v", jobs, err)
				}
				if err := client.CancelJob(context.Background(), extractJobB); err != nil {
					t.Fatalf("CancelJob: %v", err)
				}
				if len(calls) != 4 || calls[0] != "POST "+extractJobA+","+extractJobB || calls[3] != "DELETE "+extractJobB {
					t.Fatalf("calls = %v, want one batch POST, two detail GETs, one DELETE", calls)
				}
				reads := slices.Sorted(slices.Values(calls[1:3]))
				if !slices.Equal(reads, []string{"GET " + extractJobA, "GET " + extractJobB}) {
					t.Fatalf("detail reads = %v", reads)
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
	slices.Sort(detailReads)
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
		name           string
		hint           string
		clientTimeout  time.Duration
		callerDeadline time.Duration
		wantCalls      int
		wantTimeout    time.Duration
	}{
		{name: "short hint", hint: "1", clientTimeout: 3 * time.Second, wantCalls: 2},
		{name: "hint exceeds operation timeout", hint: "45", clientTimeout: 3 * time.Second, wantCalls: 1, wantTimeout: 3 * time.Second},
		{name: "hint exceeds default timeout", hint: "45", wantCalls: 1, wantTimeout: 30 * time.Second},
		{name: "caller deadline outlasts hint", hint: "45", clientTimeout: 3 * time.Second, callerDeadline: time.Minute, wantCalls: 2},
	} {
		t.Run(tc.name, func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				var calls []time.Time
				var options []xberg.Option
				if tc.clientTimeout > 0 {
					options = append(options, xberg.WithTimeout(tc.clientTimeout))
				}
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
				}, options...)
				ctx := context.Background()
				if tc.callerDeadline > 0 {
					var cancel context.CancelFunc
					ctx, cancel = context.WithTimeout(ctx, tc.callerDeadline)
					defer cancel()
				}
				err := client.CancelJob(ctx, jobUUID)
				if len(calls) != tc.wantCalls {
					t.Fatalf("calls=%d, want %d, err=%v", len(calls), tc.wantCalls, err)
				}
				hint, _ := time.ParseDuration(tc.hint + "s")
				if tc.wantCalls == 1 {
					if !errors.Is(err, context.DeadlineExceeded) || time.Since(calls[0]) != tc.wantTimeout {
						t.Fatalf("want operation deadline %v, got %v after %v", tc.wantTimeout, err, time.Since(calls[0]))
					}
				} else if err != nil || calls[1].Sub(calls[0]) < hint {
					t.Fatalf("calls=%v err=%v, want a retry no sooner than %v", calls, err, hint)
				}
			})
		})
	}
}

func TestBatchWaitRetriesTruncated429UsingItsRetryAfter(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		var polls []time.Time
		client := waitClient(t, func(r *http.Request) (*http.Response, error) {
			if r.URL.Path != jobStatusPath {
				return waitResponse(r, http.StatusOK, jobBody(jobUUID, "done.txt", "completed")), nil
			}
			polls = append(polls, time.Now())
			if len(polls) == 1 {
				return truncatedRateLimitResponse(r), nil
			}
			return waitResponse(r, http.StatusOK, fmt.Sprintf(`{"jobs":[{"id":%q,"status":"completed"}]}`, jobUUID)), nil
		})
		_, err := client.WaitForJobs(context.Background(), []string{jobUUID}, &xberg.WaitOptions{Timeout: 3 * time.Second})
		if err != nil || len(polls) != 2 || polls[1].Sub(polls[0]) < time.Second {
			t.Fatalf("polls=%v err=%v, want two polls at least one second apart", polls, err)
		}
	})
}

func TestProjectScopedWaitDeadlineIsIndependentOfSharedTierProbe(t *testing.T) {
	for _, shortStartsProbe := range []bool{false, true} {
		t.Run(fmt.Sprintf("short_starts_probe=%t", shortStartsProbe), func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				entered := make(chan struct{})
				release := make(chan struct{})
				var probes atomic.Int32
				transport := jobPollTransport(func(r *http.Request) (*http.Response, error) {
					switch r.URL.Path {
					case "/healthz":
						if probes.Add(1) == 1 {
							close(entered)
						}
						select {
						case <-release:
							return waitResponse(r, http.StatusOK, `{"tier":"pro"}`), nil
						case <-r.Context().Done():
							return nil, r.Context().Err()
						}
					case jobStatusPath:
						return waitResponse(r, http.StatusOK, fmt.Sprintf(`{"jobs":[{"id":%q,"status":"completed"}]}`, jobUUID)), nil
					default:
						return waitResponse(r, http.StatusOK, jobBody(jobUUID, "done.txt", "completed")), nil
					}
				})
				client := mustClient(t, xberg.WithBaseURL("https://example.test"), xberg.WithHTTPClient(&http.Client{Transport: transport}))
				ctx := xberg.WithProProject(context.Background(), scopeProjectID)
				short := make(chan error, 1)
				long := make(chan error, 1)
				startShort := func() {
					go func() {
						_, err := client.WaitForJobs(ctx, []string{jobUUID}, &xberg.WaitOptions{Timeout: time.Second})
						short <- err
					}()
				}
				startLong := func() {
					go func() {
						_, err := client.WaitForJob(ctx, jobUUID, &xberg.WaitOptions{Timeout: 4 * time.Second})
						long <- err
					}()
				}
				if shortStartsProbe {
					startShort()
					<-entered
					startLong()
				} else {
					startLong()
					<-entered
					startShort()
				}
				synctest.Wait()
				time.Sleep(time.Second)
				synctest.Wait()
				select {
				case err := <-short:
					var timeout *xberg.TimeoutError
					if !errors.As(err, &timeout) || timeout.Elapsed != time.Second {
						t.Errorf("short wait: %v, want one-second timeout", err)
					}
				default:
					t.Error("short wait remained blocked on shared tier probe past its deadline")
				}
				close(release)
				if err := <-long; err != nil || probes.Load() != 1 {
					t.Fatalf("long wait: %v, probe count %d, want one successful shared probe", err, probes.Load())
				}
			})
		})
	}
}

func TestBatchWaitReadsTerminalDetailsConcurrentlyWithinSharedDeadline(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		const limit = 1200 * time.Millisecond
		deadline := time.Now().Add(limit)
		ids := make([]string, 13)
		rows := make([]string, len(ids))
		for index := range ids {
			ids[index] = fmt.Sprintf("550e8400-e29b-41d4-a716-%012d", index)
			rows[index] = fmt.Sprintf(`{"id":%q,"status":"completed"}`, ids[index])
		}
		var inFlight, maxInFlight atomic.Int32
		transport := jobPollTransport(func(r *http.Request) (*http.Response, error) {
			if r.URL.Path == jobStatusPath {
				return waitResponse(r, http.StatusOK, `{"jobs":[`+strings.Join(rows, ",")+`]}`), nil
			}
			if actual, ok := r.Context().Deadline(); !ok || !actual.Equal(deadline) {
				t.Errorf("terminal detail request deadline %v, want %v", actual, deadline)
			}
			active := inFlight.Add(1)
			defer inFlight.Add(-1)
			for peak := maxInFlight.Load(); active > peak; peak = maxInFlight.Load() {
				if maxInFlight.CompareAndSwap(peak, active) {
					break
				}
			}
			id := strings.TrimPrefix(r.URL.Path, "/v1/jobs/")
			latency := 100 * time.Millisecond
			if id == ids[0] {
				latency *= 2
			}
			select {
			case <-time.After(latency):
				return waitResponse(r, http.StatusOK, jobBody(id, "done.txt", "completed")), nil
			case <-r.Context().Done():
				return nil, r.Context().Err()
			}
		})
		client := mustClient(t, xberg.WithBaseURL("https://example.test"), xberg.WithHTTPClient(&http.Client{Transport: transport}))
		input := append(slices.Clone(ids), ids[0])
		results, err := client.WaitForJobs(context.Background(), input, &xberg.WaitOptions{Timeout: limit})
		if err != nil || len(results) != len(input) || maxInFlight.Load() < 2 || maxInFlight.Load() > 8 {
			t.Fatalf("max concurrency %d, results %d, err=%v", maxInFlight.Load(), len(results), err)
		}
		for i, result := range results {
			if result == nil || result.Id.String() != input[i] {
				t.Fatalf("result %d: %v, want %s", i, result, input[i])
			}
		}
	})
}

func TestCompletedWithErrorsEndsEveryWaitAsASuccess(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		const status = "completed_with_errors"
		client := waitClient(t, func(r *http.Request) (*http.Response, error) {
			switch {
			case r.Method == http.MethodPost && r.URL.Path == jobStatusPath:
				return waitResponse(r, http.StatusOK, fmt.Sprintf(`{"jobs":[{"id":%q,"status":%q}]}`, extractJobA, status)), nil
			case r.Method == http.MethodPost:
				return waitResponse(r, http.StatusAccepted, fmt.Sprintf(`{"job_ids":[%q]}`, extractJobA)), nil
			default:
				return waitResponse(r, http.StatusOK, jobBody(extractJobA, "a.pdf", status)), nil
			}
		})
		ctx := context.Background()
		wait := &xberg.WaitOptions{Timeout: 3 * time.Second}
		single, err := client.WaitForJob(ctx, extractJobA, wait)
		if err != nil || single.Status != xberg.JobStatusCompletedWithErrors {
			t.Errorf("WaitForJob = %+v, %v", single, err)
		}
		batch, err := client.WaitForJobs(ctx, []string{extractJobA}, wait)
		if err != nil || len(batch) != 1 || batch[0] == nil || batch[0].Status != xberg.JobStatusCompletedWithErrors {
			t.Errorf("WaitForJobs = %+v, %v", batch, err)
		}
		extracted, err := client.ExtractAndWait(ctx, xberg.FileSource{Name: "a.pdf", Reader: strings.NewReader("x")},
			&xberg.ExtractAndWaitOptions{Wait: wait})
		if err != nil || extracted.Status != xberg.JobStatusCompletedWithErrors {
			t.Errorf("ExtractAndWait = %+v, %v", extracted, err)
		}
	})
	if !xberg.IsTerminalStatus(xberg.JobStatusCompletedWithErrors) {
		t.Error("IsTerminalStatus(completed_with_errors) = false")
	}
}
