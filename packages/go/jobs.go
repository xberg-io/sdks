package xberg

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"
)

// Default poll/timeout values used when [WaitOptions] is nil or has zero
// fields. Tuned to be friendly for long-running extractions while remaining
// snappy for fast jobs (sub-second OCR-free PDFs).
const (
	defaultWaitTimeout      = 5 * time.Minute
	defaultWaitPollInterval = 1 * time.Second
	maxWaitPollInterval     = 30 * time.Second
)

// jobsPath is the root of the job surface, shared by Enterprise and Pro.
const jobsPath = "/v1/jobs"

// jobPath renders a job-scoped route, escaping the job ID. suffix is appended
// verbatim and must already start with "/" when non-empty.
func jobPath(jobID, suffix string) string {
	return jobsPath + "/" + escapePathSegment(jobID) + suffix
}

// GetJob fetches a tagged extraction or crawl job record by ID.
//
// Part of the shared surface (Enterprise + Pro).
func (c *Client) GetJob(ctx context.Context, jobID string) (*GetJobResponse, error) {
	return c.getJob(ctx, jobID, false)
}

func (c *Client) getJob(ctx context.Context, jobID string, waiting bool) (*GetJobResponse, error) {
	if jobID == "" {
		return nil, fmt.Errorf("xberg: GetJob requires a non-empty jobID")
	}
	var payload json.RawMessage
	spec := requestSpec{method: methodGet, path: jobPath(jobID, "")}
	if waiting {
		spec.cooldown = &c.jobPollCooldown
	}
	if err := c.doJSON(ctx, spec, &payload); err != nil {
		return nil, err
	}
	var object map[string]json.RawMessage
	if err := json.Unmarshal(payload, &object); err != nil || object == nil {
		return nil, &ValidationError{XbergError{Status: http.StatusOK, Message: "unexpected job response shape", Body: payload}}
	}
	discriminator, tagged := object["job_type"]
	if !tagged {
		var filename string
		if value, exists := object["filename"]; exists && json.Unmarshal(value, &filename) == nil && string(value) != "null" {
			discriminator = json.RawMessage(`"extraction"`)
			object["job_type"] = discriminator
			var err error
			payload, err = json.Marshal(object)
			if err != nil {
				return nil, err
			}
		}
	}
	var kind string
	if err := json.Unmarshal(discriminator, &kind); err != nil || (kind != string(GetJobResponse0JobTypeExtraction) && kind != string(GetJobResponse1JobTypeCrawl)) {
		return nil, &ValidationError{XbergError{Status: http.StatusOK, Message: "unexpected job_type", Body: payload}}
	}
	var job GetJobResponse
	if err := json.Unmarshal(payload, &job); err != nil {
		return nil, err
	}
	var err error
	if kind == string(GetJobResponse0JobTypeExtraction) {
		_, err = job.AsGetJobResponse0()
	} else {
		_, err = job.AsGetJobResponse1()
	}
	if err != nil {
		return nil, err
	}
	return &job, nil
}

func (c *Client) getExtractionJob(ctx context.Context, jobID string, waiting bool) (*ExtractionJobResponse, error) {
	job, err := c.getJob(ctx, jobID, waiting)
	if err != nil {
		return nil, err
	}
	extraction, err := job.AsGetJobResponse0()
	if err != nil {
		return nil, err
	}
	payload, err := json.Marshal(job)
	if err != nil {
		return nil, err
	}
	if extraction.JobType != GetJobResponse0JobTypeExtraction {
		return nil, &ValidationError{XbergError{Status: http.StatusOK, Message: "expected extraction job, received crawl job", Body: payload}}
	}
	var response ExtractionJobResponse
	if err := json.Unmarshal(payload, &response); err != nil {
		return nil, err
	}
	return &response, nil
}

// CancelJob cancels a running job (DELETE /v1/jobs/{id}). It is idempotent:
// the server answers 204 both for a job that is cancelled by this call and one
// that has already reached a terminal state. A 404 (job not found in the
// caller's project) surfaces as a [NotFoundError]. A rate-limited cancel is
// retried only after the server's Retry-After. The wait is bounded by the
// deadline of ctx when it has one, else by the client's request timeout. Pass
// a ctx with a later deadline to honor a longer Retry-After.
//
// Part of the shared surface (Enterprise + Pro).
func (c *Client) CancelJob(ctx context.Context, jobID string) error {
	if jobID == "" {
		return fmt.Errorf("xberg: CancelJob requires a non-empty jobID")
	}
	spec := requestSpec{method: methodDelete, path: jobPath(jobID, ""), cooldown: &c.jobCancelCooldown}
	if _, ok := ctx.Deadline(); ok {
		return c.doJSON(ctx, spec, nil)
	}
	timeout := c.cfg.timeout
	if httpTimeout := c.cfg.httpClient.Timeout; httpTimeout > 0 && (timeout <= 0 || httpTimeout < timeout) {
		timeout = httpTimeout
	}
	if timeout <= 0 {
		timeout = defaultHTTPClientTimeout
	}
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	return c.doJSON(ctx, spec, nil)
}

// GetJobResult fetches a job's stored extraction result via
// GET /v1/jobs/{id}/result. The returned [JobResult] carries the extracted
// documents in Results (opaque JSON, one entry per document), any child job
// IDs produced by a split, and any non-fatal per-document errors. The server
// answers 409 — surfaced as a [ConflictError] — while the job has not reached a
// terminal successful state.
//
// Part of the shared surface (Enterprise + Pro).
func (c *Client) GetJobResult(ctx context.Context, jobID string) (*JobResult, error) {
	if jobID == "" {
		return nil, fmt.Errorf("xberg: GetJobResult requires a non-empty jobID")
	}
	var result JobResult
	if err := c.getJSON(ctx, jobPath(jobID, "/result"), &result); err != nil {
		return nil, err
	}
	return &result, nil
}

// GetJobPageInventory lists the page rasters stored for an extraction job
// (GET /v1/jobs/{jobID}/pages). Use [WithProProject] to select the project on Pro.
func (c *Client) GetJobPageInventory(ctx context.Context, jobID string) (*JobPageInventory, error) {
	return c.getJobPageInventory(ctx, jobID, "")
}

// GetJobPageInventoryForProject reads a job's page inventory in an explicit
// project on either tier. The project overrides any [WithProProject] selection.
func (c *Client) GetJobPageInventoryForProject(ctx context.Context, jobID, projectID string) (*JobPageInventory, error) {
	if strings.TrimSpace(projectID) == "" {
		return nil, fmt.Errorf("xberg: GetJobPageInventoryForProject requires a non-empty projectID")
	}
	return c.getJobPageInventory(ctx, jobID, projectID)
}

func (c *Client) getJobPageInventory(ctx context.Context, jobID, projectID string) (*JobPageInventory, error) {
	if jobID == "" {
		return nil, fmt.Errorf("xberg: GetJobPageInventory requires a non-empty jobID")
	}
	path := jobPath(jobID, "/pages")
	if projectID != "" {
		path += querySuffix(url.Values{"project_id": {projectID}})
	}
	var out JobPageInventory
	spec := requestSpec{method: methodGet, path: path, skipProProject: projectID != ""}
	if err := c.doJSON(ctx, spec, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// GetJobPage downloads one page raster persisted during a structured
// extraction (GET /v1/jobs/{jobID}/pages/{pageNumber}). Page numbers are
// 1-indexed and the endpoint serves image/png, so the body is returned
// undecoded.
//
// Part of the shared surface (Enterprise + Pro).
func (c *Client) GetJobPage(ctx context.Context, jobID string, pageNumber int) ([]byte, error) {
	if jobID == "" {
		return nil, fmt.Errorf("xberg: GetJobPage requires a non-empty jobID")
	}
	return c.getBytes(ctx, jobPath(jobID, "/pages/"+strconv.Itoa(pageNumber)))
}

// ListJobs lists jobs via GET /v1/jobs (paginated). A non-positive limit or
// offset is omitted from the query string.
//
// Part of the shared surface (Enterprise + Pro).
func (c *Client) ListJobs(ctx context.Context, limit, offset int) (*ListJobsResponse, error) {
	path := jobsPath + pageQuery(limit, offset)
	var out ListJobsResponse
	if err := c.getJSON(ctx, path, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// Audit fetches audit-log entries via GET /v1/audit. An empty action or a
// non-positive limit/offset is omitted from the query string.
//
// Part of the shared surface (Enterprise + Pro).
func (c *Client) Audit(ctx context.Context, action string, limit, offset int) (*ListAuditEntriesResponse, error) {
	q := pageValues(limit, offset)
	if action != "" {
		q.Set("action", action)
	}
	path := "/v1/audit" + querySuffix(q)
	var out ListAuditEntriesResponse
	if err := c.getJSON(ctx, path, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// WaitForJob polls GET /v1/jobs/{id} until the job reaches a terminal status or
// the configured timeout elapses. It returns the terminal [ExtractionJobResponse] on a
// successful state (completed / partial_success / completed_with_errors); a
// failed or cancelled job yields an error wrapping the server-supplied message.
//
// Part of the shared surface (Enterprise + Pro).
func (c *Client) WaitForJob(
	ctx context.Context,
	jobID string,
	opts *WaitOptions,
) (*ExtractionJobResponse, error) {
	options := normaliseWaitOptions(opts)
	start := time.Now()
	waitCtx, cancel := context.WithTimeout(ctx, options.Timeout)
	defer cancel()
	pollInterval := options.PollInterval
	for {
		job, err := c.getExtractionJob(waitCtx, jobID, true)
		if err != nil {
			return nil, jobWaitError(ctx, waitCtx, jobID, start, err)
		}
		if IsTerminalStatus(job.Status) {
			return jobFromTerminal(jobID, job)
		}
		if err := waitDelay(waitCtx, pollInterval); err != nil {
			return nil, jobWaitError(ctx, waitCtx, jobID, start, err)
		}
		if options.Backoff == BackoffExponential {
			pollInterval = nextPollInterval(pollInterval)
		}
	}
}

func jobWaitError(parent, wait context.Context, jobID string, start time.Time, err error) error {
	if parent.Err() != nil {
		return parent.Err()
	}
	if wait.Err() != nil {
		return &TimeoutError{JobID: jobID, Elapsed: time.Since(start)}
	}
	return err
}

// ExtractAndWait is a convenience wrapper that submits a single document and
// blocks until extraction completes, returning the terminal [ExtractionJobResponse]. The
// extraction options and wait policy can be overridden via opts; either field
// may be nil to accept defaults.
//
// Part of the shared surface (Enterprise + Pro).
func (c *Client) ExtractAndWait(
	ctx context.Context,
	file FileSource,
	opts *ExtractAndWaitOptions,
) (*ExtractionJobResponse, error) {
	var extract *ExtractOptions
	var wait *WaitOptions
	if opts != nil {
		extract = opts.Extract
		wait = opts.Wait
	}
	job, err := c.Extract(ctx, file, extract)
	if err != nil {
		return nil, err
	}
	return c.WaitForJob(ctx, job.Id.String(), wait)
}

func normaliseWaitOptions(opts *WaitOptions) WaitOptions {
	out := WaitOptions{
		Timeout:      defaultWaitTimeout,
		PollInterval: defaultWaitPollInterval,
		Backoff:      BackoffExponential,
	}
	if opts == nil {
		return out
	}
	if opts.Timeout > 0 {
		out.Timeout = opts.Timeout
	}
	if opts.PollInterval > 0 {
		out.PollInterval = opts.PollInterval
	}
	out.Backoff = opts.Backoff
	return out
}

func nextPollInterval(current time.Duration) time.Duration {
	if current >= maxWaitPollInterval/2 {
		return maxWaitPollInterval
	}
	return current * 2
}

// jobFromTerminal returns a terminal job or maps a failed/cancelled state to an
// [*XbergError] carrying the job as Body and the server's reason when it sent one.
func jobFromTerminal(jobID string, job *ExtractionJobResponse) (*ExtractionJobResponse, error) {
	var message string
	switch job.Status {
	case JobStatusCompleted, JobStatusPartialSuccess, JobStatusCompletedWithErrors:
		return job, nil
	case JobStatusFailed:
		message = fmt.Sprintf("job %s failed", jobID)
		if detail := jobFailureDetail(job); detail != "" {
			message += ": " + detail
		}
	case JobStatusCancelled:
		message = fmt.Sprintf("job %s was cancelled", jobID)
	default:
		message = fmt.Sprintf("job %s reached unrecognized terminal status %q", jobID, job.Status)
	}
	body, err := json.Marshal(job)
	if err != nil {
		return nil, fmt.Errorf("xberg: %s: encoding the job: %w", message, err)
	}
	return nil, &XbergError{Message: message, Body: body}
}

// jobFailureDetail best-effort extracts a human-readable failure message from a
// terminal job: its error field, else its inlined extraction result.
func jobFailureDetail(job *ExtractionJobResponse) string {
	if job.Error != nil && *job.Error != "" {
		return *job.Error
	}
	if job.Result != nil {
		return job.Result.Content
	}
	return ""
}

// pageValues builds the shared limit/offset query values, omitting
// non-positive values so the server's own defaults apply.
func pageValues(limit, offset int) url.Values {
	q := url.Values{}
	if limit > 0 {
		q.Set("limit", strconv.Itoa(limit))
	}
	if offset > 0 {
		q.Set("offset", strconv.Itoa(offset))
	}
	return q
}

// querySuffix renders values as a "?k=v" suffix, or "" when nothing is set.
func querySuffix(values url.Values) string {
	if encoded := values.Encode(); encoded != "" {
		return "?" + encoded
	}
	return ""
}

// pageQuery builds a "?limit=&offset=" suffix, omitting non-positive values.
func pageQuery(limit, offset int) string {
	return querySuffix(pageValues(limit, offset))
}
