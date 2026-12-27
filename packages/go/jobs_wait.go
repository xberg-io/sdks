package xberg

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"slices"
	"sync"
	"time"

	"github.com/google/uuid"
)

const (
	batchJobStatusPath     = jobsPath + "/status"
	maxBatchJobStatusIDs   = 100
	maxTerminalDetailReads = 8
	legacyJobReadInterval  = 200 * time.Millisecond
)

type batchJobStatusRequest struct {
	JobIDs    []string `json:"job_ids"`
	ProjectID string   `json:"project_id,omitempty"`
}

type batchJobStatusRow struct {
	ID     string          `json:"id"`
	Status json.RawMessage `json:"status"`
}

type jobWaiter struct {
	client       *Client
	projectID    string
	ids          []string
	positions    map[string][]int
	results      []*ExtractionJobResponse
	legacy       bool
	nextLegacyAt time.Time
}

// WaitForJobs polls batches of unique job IDs and returns full extraction
// metadata in input order, including for repeated IDs. An individual error
// stops the wait and any successful results already collected are returned.
// Older servers are polled one job at a time when the router reports that
// the batch operation is unavailable.
//
// Part of the shared surface (Enterprise + Pro).
func (c *Client) WaitForJobs(
	ctx context.Context,
	jobIDs []string,
	opts *WaitOptions,
) ([]*ExtractionJobResponse, error) {
	if len(jobIDs) == 0 {
		return nil, nil
	}
	options := normaliseWaitOptions(opts)
	start := time.Now()
	waitCtx, cancel := context.WithTimeout(ctx, options.Timeout)
	defer cancel()
	waiter := jobWaiter{
		client:    c,
		positions: make(map[string][]int, len(jobIDs)),
		results:   make([]*ExtractionJobResponse, len(jobIDs)),
	}
	for index, id := range jobIDs {
		if id == "" {
			return waiter.results, fmt.Errorf("xberg: GetJob requires a non-empty jobID")
		}
		if parsed, err := uuid.Parse(id); err == nil {
			id = parsed.String()
		}
		if _, seen := waiter.positions[id]; !seen {
			waiter.ids = append(waiter.ids, id)
		}
		waiter.positions[id] = append(waiter.positions[id], index)
	}
	if projectID, selected := ctx.Value(proProjectKey{}).(string); selected {
		if err := c.validateJobProject(waitCtx, projectID); err != nil {
			return waiter.results, waiter.waitError(ctx, waitCtx, start, err)
		}
		waiter.projectID = projectID
	}
	err := waiter.run(waitCtx, options)
	return waiter.results, waiter.waitError(ctx, waitCtx, start, err)
}

func (w *jobWaiter) run(ctx context.Context, options WaitOptions) error {
	active := w.ids
	pollInterval := options.PollInterval
	for {
		next := make([]string, 0, len(active))
		for ids := range slices.Chunk(active, maxBatchJobStatusIDs) {
			pending, err := w.poll(ctx, ids)
			if err != nil {
				return err
			}
			next = append(next, pending...)
		}
		if len(next) == 0 {
			return nil
		}
		active = next
		if err := waitDelay(ctx, pollInterval); err != nil {
			return err
		}
		if options.Backoff == BackoffExponential {
			pollInterval = nextPollInterval(pollInterval)
		}
	}
}

func (w *jobWaiter) waitError(parent, wait context.Context, start time.Time, err error) error {
	if err == nil || wait.Err() == nil {
		return err
	}
	for _, id := range w.ids {
		if w.results[w.positions[id][0]] == nil {
			return jobWaitError(parent, wait, id, start, err)
		}
	}
	return err
}

func (w *jobWaiter) poll(ctx context.Context, ids []string) ([]string, error) {
	if w.legacy {
		return w.pollLegacy(ctx, ids)
	}
	statuses, err := w.pollBatch(ctx, ids)
	if batchJobRouteUnavailable(err) {
		w.legacy = true
		return w.pollLegacy(ctx, ids)
	}
	if err != nil {
		return nil, err
	}
	pending := make([]string, 0, len(ids))
	terminal := make([]string, 0, len(ids))
	missing := ""
	for index, id := range ids {
		status := statuses[index]
		if status == "" {
			missing = id
			break
		}
		if IsTerminalStatus(status) {
			terminal = append(terminal, id)
		} else {
			pending = append(pending, id)
		}
	}
	if err := w.collectBatchTerminal(ctx, terminal); err != nil {
		return nil, err
	}
	if missing != "" {
		return nil, &NotFoundError{XbergError{
			Status:  http.StatusNotFound,
			Code:    "job_not_found",
			Message: "Job not found: " + missing,
		}}
	}
	return pending, nil
}

func (w *jobWaiter) collectBatchTerminal(ctx context.Context, ids []string) error {
	type detail struct {
		job *ExtractionJobResponse
		err error
	}
	for batch := range slices.Chunk(ids, maxTerminalDetailReads) {
		if err := ctx.Err(); err != nil {
			return err
		}
		details := make([]detail, len(batch))
		var reads sync.WaitGroup
		for index, id := range batch {
			reads.Go(func() {
				details[index].job, details[index].err = w.client.getExtractionJob(ctx, id, true)
			})
		}
		reads.Wait()
		for index, result := range details {
			if result.err != nil {
				return result.err
			}
			if err := w.collectTerminal(batch[index], result.job); err != nil {
				return err
			}
		}
	}
	return nil
}

func (w *jobWaiter) pollBatch(ctx context.Context, ids []string) ([]JobStatus, error) {
	spec, err := withJSONBody(requestSpec{
		method:    methodPost,
		path:      batchJobStatusPath,
		retrySafe: true,
		cooldown:  &w.client.jobPollCooldown,
	}, batchJobStatusRequest{JobIDs: ids, ProjectID: w.projectID})
	if err != nil {
		return nil, err
	}
	var response struct {
		Jobs []batchJobStatusRow `json:"jobs"`
	}
	if err := w.client.doJSON(ctx, spec, &response); err != nil {
		return nil, err
	}
	if len(response.Jobs) != len(ids) {
		return nil, &ValidationError{XbergError{Status: http.StatusOK, Message: "unexpected number of batch job statuses"}}
	}
	statuses := make([]JobStatus, len(ids))
	for index, row := range response.Jobs {
		if row.ID != ids[index] || len(row.Status) == 0 {
			return nil, &ValidationError{XbergError{Status: http.StatusOK, Message: "unexpected batch job status entry"}}
		}
		if string(row.Status) == jsonNull {
			continue
		}
		if err := json.Unmarshal(row.Status, &statuses[index]); err != nil || !knownJobStatus(statuses[index]) {
			return nil, &ValidationError{XbergError{Status: http.StatusOK, Message: "unexpected batch job status value"}}
		}
	}
	return statuses, nil
}

func batchJobRouteUnavailable(err error) bool {
	var apiErr *XbergError
	if !errors.As(err, &apiErr) {
		return false
	}
	switch apiErr.Status {
	case http.StatusNotFound:
		return apiErr.Code == "route_not_found" || apiErr.Code == "not_found" && apiErr.Message == http.StatusText(http.StatusNotFound)
	case http.StatusMethodNotAllowed:
		return apiErr.Code == "method_not_allowed"
	default:
		return false
	}
}

func (w *jobWaiter) pollLegacy(ctx context.Context, ids []string) ([]string, error) {
	pending := make([]string, 0, len(ids))
	for _, id := range ids {
		if err := waitDelay(ctx, time.Until(w.nextLegacyAt)); err != nil {
			return nil, err
		}
		job, err := w.client.getExtractionJob(ctx, id, true)
		if err != nil {
			return nil, err
		}
		w.nextLegacyAt = time.Now().Add(legacyJobReadInterval)
		if !IsTerminalStatus(job.Status) {
			pending = append(pending, id)
			continue
		}
		if err := w.collectTerminal(id, job); err != nil {
			return nil, err
		}
	}
	return pending, nil
}

func (w *jobWaiter) collectTerminal(id string, job *ExtractionJobResponse) error {
	result, err := jobFromTerminal(id, job)
	if err != nil {
		return err
	}
	for _, index := range w.positions[id] {
		w.results[index] = result
	}
	return nil
}
