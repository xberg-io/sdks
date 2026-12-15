//go:build live

package xberg_test

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	xberg "github.com/xberg-io/sdks/packages/go"
)

const liveWaitTimeout = 5 * time.Minute

var liveWait = &xberg.WaitOptions{
	Timeout:      liveWaitTimeout,
	PollInterval: 500 * time.Millisecond,
	Backoff:      xberg.BackoffConstant,
}

// TestLiveDeployment runs the fixed deployment census against a shared Pro or
// Enterprise deployment with one project API key. Under the live tag a missing
// variable fails the run; it never skips.
func TestLiveDeployment(t *testing.T) {
	tier := os.Getenv("XBERG_LIVE_TIER")
	plan, err := liveDeploymentPlan(tier)
	if err != nil {
		t.Fatal(err)
	}
	names := make([]string, len(plan))
	for index, check := range plan {
		names[index] = check.name
	}
	t.Logf("deployment census (%s, %d rows): %q", tier, len(plan), names)
	baseURL := strings.TrimRight(os.Getenv("XBERG_LIVE_BASE_URL"), "/")
	key := os.Getenv("XBERG_API_KEY")
	var missing []string
	for name, value := range map[string]string{"XBERG_LIVE_BASE_URL": baseURL, "XBERG_API_KEY": key} {
		if value == "" {
			missing = append(missing, name)
		}
	}
	slices.Sort(missing)
	if len(missing) > 0 {
		t.Fatalf("%s required for the deployment profile; nothing ran", strings.Join(missing, ", "))
	}
	client, err := xberg.New(
		xberg.WithBaseURL(baseURL),
		xberg.WithAPIKey(key),
		xberg.WithTarget(xberg.Target(tier)),
	)
	if err != nil {
		t.Fatal(redactCredentials(err.Error(), key))
	}
	runID := os.Getenv("XBERG_LIVE_RUN_ID")
	if runID == "" {
		runID = uuid.NewString()[:12]
	}
	run := &liveRun{client: client, baseURL: baseURL, tier: tier, runID: runID}
	operations := map[string]func(context.Context) error{
		"live server tier":                                 run.checkTier,
		liveSurfaceCheck:                                   run.checkSurface,
		"single extraction round trip":                     run.checkSingle,
		"two concurrent extractions through the bulk wait": run.checkBulkWait,
		"terminal-cancel of a completed job":               run.checkTerminalCancel,
		"missing job typed 404":                            run.checkMissingJob,
		"saved preset create/get/delete":                   run.checkSavedPreset,
	}
	rows := runLiveChecks(t, plan, operations, key)
	passed, skipped := 0, 0
	for _, row := range rows {
		switch row.status {
		case "passed":
			passed++
		case "skipped":
			skipped++
		}
	}
	t.Logf("Go deployment census: %d passed, %d skipped, %d planned", passed, skipped, len(plan))
	if err := checkLiveCensus(plan, rows); err != nil {
		t.Fatal(err)
	}
}

// runLiveChecks runs each planned check once and records one row for it,
// redacting the project key from any failure detail.
func runLiveChecks(
	t *testing.T,
	plan []liveCheck,
	operations map[string]func(context.Context) error,
	key string,
) []liveRow {
	t.Helper()
	rows := make([]liveRow, 0, len(plan))
	for _, check := range plan {
		if check.skip != "" {
			rows = append(rows, liveRow{name: check.name, status: "skipped", detail: check.skip})
			t.Logf("SKIP %s: skipped: %s", check.name, check.skip)
			continue
		}
		operation, ok := operations[check.name]
		if !ok {
			rows = append(rows, liveRow{name: check.name, status: "failed", detail: "no operation for this check"})
			continue
		}
		ctx, cancel := context.WithTimeout(context.Background(), 2*liveWaitTimeout)
		err := operation(ctx)
		cancel()
		if err != nil {
			detail := redactCredentials(err.Error(), key)
			rows = append(rows, liveRow{name: check.name, status: "failed", detail: detail})
			t.Logf("FAIL %s: %s", check.name, detail)
			continue
		}
		rows = append(rows, liveRow{name: check.name, status: "passed"})
		t.Logf("PASS %s", check.name)
	}
	return rows
}

type liveRun struct {
	client       *xberg.Client
	baseURL      string
	tier         string
	runID        string
	completedJob string
}

func (r *liveRun) marker(name string) string {
	return fmt.Sprintf("sdk-ci-%s-go-%s-%s", r.runID, name, uuid.NewString()[:12])
}

func (r *liveRun) get(ctx context.Context, path string, out any) error {
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, r.baseURL+path, nil)
	if err != nil {
		return err
	}
	noRedirect := &http.Client{CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	response, err := noRedirect.Do(request)
	if err != nil {
		return err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return fmt.Errorf("%s answered %d", path, response.StatusCode)
	}
	return json.NewDecoder(response.Body).Decode(out)
}

func (r *liveRun) checkTier(ctx context.Context) error {
	var health struct {
		Tier string `json:"tier"`
	}
	if err := r.get(ctx, "/healthz", &health); err != nil {
		return err
	}
	if health.Tier != r.tier {
		return fmt.Errorf("live server tier %q differs from the requested SDK target %q", health.Tier, r.tier)
	}
	return nil
}

type livePaths map[string]map[string]json.RawMessage

func liveOperations(paths livePaths) map[string]bool {
	operations := make(map[string]bool)
	for path, item := range paths {
		for method := range item {
			switch method {
			case "get", "post", "put", "patch", "delete":
				operations[strings.ToUpper(method)+" "+path] = true
			}
		}
	}
	return operations
}

func (r *liveRun) checkSurface(ctx context.Context) error {
	var served struct {
		Paths livePaths `json:"paths"`
	}
	if err := r.get(ctx, "/api-doc/openapi.json", &served); err != nil {
		return err
	}
	spec := filepath.Join("..", "..", "spec", "api", "openapi.yaml")
	output, err := exec.CommandContext(ctx, "yq", "-o=json", ".paths", spec).Output()
	if err != nil {
		return fmt.Errorf("convert the vendored spec with yq: %w", err)
	}
	var vendored livePaths
	if err := json.Unmarshal(output, &vendored); err != nil {
		return err
	}
	expected := liveOperations(vendored)
	if len(expected) == 0 {
		return errors.New("vendored OpenAPI declares no operations")
	}
	actual := liveOperations(served.Paths)
	var missing []string
	for operation := range expected {
		if !actual[operation] {
			missing = append(missing, operation)
		}
	}
	if len(missing) > 0 {
		return fmt.Errorf("vendored operations missing from the live server: %q", missing)
	}
	return nil
}

func (r *liveRun) submit(ctx context.Context, name string) (string, string, error) {
	marker := r.marker(name)
	content := "Xberg SDK deployment fixture " + marker + "\n"
	job, err := r.client.Extract(ctx, xberg.FileSource{Name: marker + ".txt", Reader: strings.NewReader(content)}, nil)
	if err != nil {
		return "", "", err
	}
	return job.Id.String(), marker, nil
}

func (r *liveRun) requireMarker(ctx context.Context, jobID, marker string) error {
	result, err := r.client.GetJobResult(ctx, jobID)
	if err != nil {
		return err
	}
	if result.JobId.String() != jobID {
		return errors.New("result belongs to another job")
	}
	if result.Status != "completed" {
		return fmt.Errorf("job %s ended %s", jobID, result.Status)
	}
	if result.Results == nil || len(*result.Results) != 1 {
		return errors.New("one text upload must return exactly one extracted document")
	}
	if !bytes.Contains([]byte((*result.Results)[0].Content), []byte(marker)) {
		return errors.New("extracted content lost the run marker")
	}
	return nil
}

func (r *liveRun) checkSingle(ctx context.Context) error {
	jobID, marker, err := r.submit(ctx, "single")
	if err != nil {
		return err
	}
	job, err := r.client.WaitForJob(ctx, jobID, liveWait)
	if err != nil {
		return err
	}
	if job.Id.String() != jobID || job.Status != "completed" {
		return fmt.Errorf("single job %s ended %s", jobID, job.Status)
	}
	if err := r.requireMarker(ctx, jobID, marker); err != nil {
		return err
	}
	r.completedJob = jobID
	return nil
}

func (r *liveRun) checkBulkWait(ctx context.Context) error {
	var ids, markers []string
	for index := range 2 {
		jobID, marker, err := r.submit(ctx, fmt.Sprintf("bulk-%d", index))
		if err != nil {
			return err
		}
		ids = append(ids, jobID)
		markers = append(markers, marker)
	}
	if ids[0] == ids[1] {
		return errors.New("two submissions returned the same job")
	}
	jobs, err := r.client.WaitForJobs(ctx, ids, liveWait)
	if err != nil {
		return err
	}
	if len(jobs) != 2 || jobs[0].Id.String() != ids[0] || jobs[1].Id.String() != ids[1] {
		return errors.New("bulk wait lost the request order")
	}
	for index, jobID := range ids {
		if err := r.requireMarker(ctx, jobID, markers[index]); err != nil {
			return err
		}
	}
	return nil
}

func (r *liveRun) checkTerminalCancel(ctx context.Context) error {
	if r.completedJob == "" {
		return errors.New("no completed job to cancel; the single extraction check failed")
	}
	if err := r.client.CancelJob(ctx, r.completedJob); err != nil {
		return err
	}
	response, err := r.client.GetJob(ctx, r.completedJob)
	if err != nil {
		return err
	}
	job, err := response.AsGetJobResponse0()
	if err != nil {
		return err
	}
	if job.Status != "completed" {
		return fmt.Errorf("cancel changed a completed job to %s", job.Status)
	}
	return nil
}

func liveNotFound(err error) error {
	var notFound *xberg.NotFoundError
	if !errors.As(err, &notFound) || notFound.Status != http.StatusNotFound {
		return fmt.Errorf("expected NotFoundError (404), got %v", err)
	}
	return nil
}

func (r *liveRun) checkMissingJob(ctx context.Context) error {
	_, err := r.client.GetJob(ctx, uuid.NewString())
	return liveNotFound(err)
}

func (r *liveRun) checkSavedPreset(ctx context.Context) (err error) {
	name := r.marker("preset")
	created, err := r.client.CreateSavedPreset(ctx, xberg.CreateSavedPresetRequest{
		Name:              name,
		PreferredCallMode: "text_only",
		Schema:            map[string]any{"type": "object"},
	})
	if err != nil {
		return err
	}
	presetID := created.Id.String()
	defer func() {
		// ~keep The check's own context may already be spent, and the preset must still go.
		cleanup, cancel := context.WithTimeout(context.Background(), time.Minute)
		defer cancel()
		if deleteErr := r.client.DeleteSavedPreset(cleanup, presetID); deleteErr != nil && err == nil {
			err = deleteErr
		}
		if err == nil {
			_, readErr := r.client.GetSavedPreset(cleanup, presetID)
			err = liveNotFound(readErr)
		}
	}()
	if !created.Success {
		return errors.New("saved preset creation did not report success")
	}
	detail, err := r.client.GetSavedPreset(ctx, presetID)
	if err != nil {
		return err
	}
	if detail.Name != name {
		return errors.New("saved preset name did not round-trip")
	}
	return nil
}
