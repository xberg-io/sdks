package xberg_test

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"strings"
	"sync"
	"testing"
	"testing/synctest"
	"time"

	xberg "github.com/xberg-io/sdks/packages/go"
)

func jobRateLimit(r *http.Request, retryAfter string) *http.Response {
	response := waitResponse(r, http.StatusTooManyRequests, `{"error":{"code":"rate_limited"}}`)
	response.Header.Set("Retry-After", retryAfter)
	return response
}

type rateLimitBodyBarrier struct{ entered, release chan struct{} }

func (b rateLimitBodyBarrier) Read(_ []byte) (int, error) {
	close(b.entered)
	<-b.release
	return 0, io.EOF
}

func TestPollCooldownFromHeadersBlocksSiblingWaitsButNotGetOrCancel(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ctx := context.Background()
		starts := time.Now()
		barrier := rateLimitBodyBarrier{entered: make(chan struct{}), release: make(chan struct{})}
		var batches, waits, ordinary, cancels []time.Duration
		client := waitClient(t, func(r *http.Request) (*http.Response, error) {
			elapsed := time.Since(starts)
			switch {
			case r.URL.Path == jobStatusPath:
				batches = append(batches, elapsed)
				if len(batches) == 1 {
					response := jobRateLimit(r, "5")
					response.Body = io.NopCloser(barrier)
					return response, nil
				}
				var request statusRequestFixture
				if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
					return nil, err
				}
				return waitResponse(r, http.StatusOK, fmt.Sprintf(`{"jobs":[{"id":%q,"status":"completed"}]}`, request.JobIDs[0])), nil
			case r.Method == http.MethodDelete:
				cancels = append(cancels, elapsed)
				return waitResponse(r, http.StatusNoContent, ""), nil
			case r.URL.Path == "/v1/jobs/"+extractJobB:
				ordinary = append(ordinary, elapsed)
			default:
				waits = append(waits, elapsed)
			}
			id := strings.TrimPrefix(r.URL.Path, "/v1/jobs/")
			return waitResponse(r, http.StatusOK, jobBody(id, "fixture.txt", "completed")), nil
		})
		batch := make(chan error, 1)
		go func() {
			_, err := client.WaitForJobs(ctx, []string{extractJobA}, nil)
			batch <- err
		}()
		<-barrier.entered

		if _, err := client.GetJob(ctx, extractJobB); err != nil {
			t.Errorf("ordinary GetJob: %v", err)
		}
		if err := client.CancelJob(ctx, extractJobB); err != nil {
			t.Errorf("independent cancellation: %v", err)
		}
		other := waitClient(t, func(r *http.Request) (*http.Response, error) {
			if time.Since(starts) != 0 {
				t.Error("a separate client inherited the cooldown")
			}
			return waitResponse(r, http.StatusOK, jobBody(jobUUID, "fixture.txt", "completed")), nil
		})
		if _, err := other.WaitForJob(ctx, jobUUID, nil); err != nil {
			t.Errorf("other client wait: %v", err)
		}
		_, err := client.WaitForJob(ctx, jobUUID, &xberg.WaitOptions{Timeout: time.Second})
		checkJobCooldownTimeout(t, err, time.Second)
		if len(waits) != 0 {
			t.Errorf("short wait sends=%v; want no request", waits)
		}
		_, err = client.WaitForJobs(ctx, []string{extractJobB}, &xberg.WaitOptions{Timeout: time.Second})
		checkJobCooldownTimeout(t, err, time.Second)
		if len(batches) != 1 {
			t.Errorf("short batch wait sends=%v; want only the original batch request", batches)
		}
		close(barrier.release)
		if _, err := client.WaitForJob(ctx, jobUUID, nil); err != nil {
			t.Errorf("long wait: %v", err)
		}
		if err := <-batch; err != nil {
			t.Errorf("batch wait: %v", err)
		}
		checkPollWakeTimes(t, batches, waits)
		if len(ordinary) != 1 || ordinary[0] != 0 || len(cancels) != 1 || cancels[0] != 0 {
			t.Errorf("ordinary GET sends=%v, cancel sends=%v; want immediate independent requests", ordinary, cancels)
		}
	})
}

func checkPollWakeTimes(t *testing.T, batches, waits []time.Duration) {
	t.Helper()
	if len(batches) != 2 || batches[1] < 5*time.Second || len(waits) != 2 || waits[0] < 5*time.Second || waits[1] < 5*time.Second {
		t.Fatalf("batch sends=%v, wait GET sends=%v; want all after the five-second cooldown except the first POST", batches, waits)
	}
	if batches[1] == waits[0] && waits[0] == waits[1] {
		t.Errorf("all waiting status requests shared the same wake time %v", batches[1])
	}
}

func checkJobCooldownTimeout(t *testing.T, err error, elapsed time.Duration) {
	t.Helper()
	var timeout *xberg.TimeoutError
	if !errors.As(err, &timeout) || timeout.Elapsed != elapsed {
		t.Errorf("wait err=%v; want timeout after %s", err, elapsed)
	}
}

func TestCancelCooldownIsSharedWithoutDelayingJobWaits(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		ctx := context.Background()
		starts := time.Now()
		var cancels, waits []time.Duration
		client := waitClient(t, func(r *http.Request) (*http.Response, error) {
			if r.Method == http.MethodDelete {
				cancels = append(cancels, time.Since(starts))
				if len(cancels) == 1 {
					return jobRateLimit(r, "5"), nil
				}
				return waitResponse(r, http.StatusNoContent, ""), nil
			}
			waits = append(waits, time.Since(starts))
			return waitResponse(r, http.StatusOK, jobBody(jobUUID, "fixture.txt", "completed")), nil
		})
		first := make(chan error, 1)
		go func() { first <- client.CancelJob(ctx, extractJobA) }()
		synctest.Wait()
		if _, err := client.WaitForJob(ctx, jobUUID, nil); err != nil {
			t.Errorf("independent wait: %v", err)
		}
		short, cancel := context.WithTimeout(ctx, time.Second)
		defer cancel()
		if err := client.CancelJob(short, extractJobB); !errors.Is(err, context.DeadlineExceeded) || len(cancels) != 1 {
			t.Errorf("short cancellation err=%v, sends=%v; want deadline before transmission", err, cancels)
		}
		if err := client.CancelJob(ctx, extractJobB); err != nil {
			t.Errorf("second cancellation: %v", err)
		}
		if err := <-first; err != nil {
			t.Errorf("first cancellation: %v", err)
		}
		if len(cancels) != 3 || cancels[1] < 5*time.Second || cancels[2] < 5*time.Second || len(waits) != 1 || waits[0] != 0 {
			t.Errorf("cancel sends=%v and wait sends=%v; want delayed DELETE requests and immediate GET", cancels, waits)
		}
	})
}

func TestPollCooldownRechecksTheLongestInFlightRateLimit(t *testing.T) {
	for _, longFirst := range []bool{false, true} {
		t.Run(fmt.Sprintf("long_first=%t", longFirst), func(t *testing.T) {
			synctest.Test(t, func(t *testing.T) {
				ctx := context.Background()
				starts := time.Now()
				entered := make(chan string, 2)
				shortReply, longReply := make(chan struct{}), make(chan struct{})
				replies := map[string]chan struct{}{extractJobA: shortReply, extractJobB: longReply}
				var mu sync.Mutex
				requests := make(map[string][]time.Duration)
				transport := jobPollTransport(func(r *http.Request) (*http.Response, error) {
					id := strings.TrimPrefix(r.URL.Path, "/v1/jobs/")
					mu.Lock()
					requests[id] = append(requests[id], time.Since(starts))
					first := len(requests[id]) == 1
					mu.Unlock()
					if first && replies[id] != nil {
						entered <- id
						<-replies[id]
						if id == extractJobB {
							return jobRateLimit(r, "5"), nil
						}
						return jobRateLimit(r, "1"), nil
					}
					return waitResponse(r, http.StatusOK, jobBody(id, "fixture.txt", "completed")), nil
				})
				client := mustClient(t, xberg.WithBaseURL("https://example.test"), xberg.WithHTTPClient(&http.Client{Transport: transport}))
				completed := make(chan error, 2)
				for _, id := range []string{extractJobA, extractJobB} {
					go func() {
						_, err := client.WaitForJob(ctx, id, nil)
						completed <- err
					}()
				}
				<-entered
				<-entered
				firstReply, secondReply := shortReply, longReply
				if longFirst {
					firstReply, secondReply = longReply, shortReply
				}
				close(firstReply)
				synctest.Wait()
				close(secondReply)
				for range 2 {
					if err := <-completed; err != nil {
						t.Errorf("wait: %v", err)
					}
				}
				for _, id := range []string{extractJobA, extractJobB} {
					if seen := requests[id]; len(seen) != 2 || seen[1] < 5*time.Second {
						t.Errorf("job %s sends=%v; want retry after the longer five-second cooldown", id, seen)
					}
				}
			})
		})
	}
}

func TestPollCooldownDoesNotConsumeConfiguredGatewayRetry(t *testing.T) {
	synctest.Test(t, func(t *testing.T) {
		started := time.Now()
		var sends []time.Duration
		client := waitClient(t, func(r *http.Request) (*http.Response, error) {
			sends = append(sends, time.Since(started))
			switch len(sends) {
			case 1:
				return jobRateLimit(r, "1"), nil
			case 2:
				return waitResponse(r, http.StatusServiceUnavailable, `{"error":"retry"}`), nil
			default:
				return waitResponse(r, http.StatusOK, jobBody(jobUUID, "done.txt", "completed")), nil
			}
		}, xberg.WithRetries(1))
		if _, err := client.WaitForJob(context.Background(), jobUUID, nil); err != nil || len(sends) != 3 || sends[1] < time.Second {
			t.Fatalf("sends=%v err=%v; want 429 delayed retry and a separate gateway retry", sends, err)
		}
	})
}
