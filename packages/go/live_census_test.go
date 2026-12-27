package xberg_test

import (
	"errors"
	"fmt"
	"slices"
	"strings"
	"testing"
)

// liveSurfaceCheck is skipped on Pro: the demo serves /api-doc/openapi.json
// behind an identity-aware proxy, so the census records the skip as a row.
const liveSurfaceCheck = "served OpenAPI includes vendored operations"

type liveCheck struct {
	name string
	skip string
}

type liveRow struct {
	name   string
	status string
	detail string
}

func liveDeploymentPlan(tier string) ([]liveCheck, error) {
	if tier != "pro" && tier != "enterprise" {
		return nil, fmt.Errorf("XBERG_LIVE_TIER must be pro or enterprise, got %q", tier)
	}
	surface := liveCheck{name: liveSurfaceCheck}
	if tier == "pro" {
		surface.skip = "IAP"
	}
	return []liveCheck{
		{name: "live server tier"},
		surface,
		{name: "single extraction round trip"},
		{name: "two concurrent extractions through the bulk wait"},
		{name: "terminal-cancel of a completed job"},
		{name: "missing job typed 404"},
		{name: "saved preset create/get/delete"},
	}, nil
}

// checkLiveCensus requires exactly the planned rows, in order, each passed or
// skipped for its planned reason, so a check that never ran fails the run.
func checkLiveCensus(plan []liveCheck, rows []liveRow) error {
	if len(plan) == 0 {
		return errors.New("deployment plan must not be empty")
	}
	planned := make([]string, len(plan))
	for index, check := range plan {
		planned[index] = check.name
	}
	recorded := make([]string, len(rows))
	for index, row := range rows {
		recorded[index] = row.name
	}
	if !slices.Equal(planned, recorded) {
		return fmt.Errorf("census rows differ from the plan: planned %q, recorded %q", planned, recorded)
	}
	var mismatched []string
	for index, check := range plan {
		row := rows[index]
		passed := check.skip == "" && row.status == "passed"
		skipped := check.skip != "" && row.status == "skipped" && row.detail == check.skip
		if !passed && !skipped {
			mismatched = append(mismatched, fmt.Sprintf("%s (%s)", row.name, row.status))
		}
	}
	if len(mismatched) > 0 {
		return fmt.Errorf("census failed: %s", strings.Join(mismatched, ", "))
	}
	return nil
}

// liveDeploymentConfiguredPaths are dropped from the served Enterprise document unless the
// deployment configures a suggestion model or lexical intake; /healthz does not report which.
var liveDeploymentConfiguredPaths = map[string]bool{
	"/v1/preset-suggestions":                                true,
	"/v1/preset-suggestions/saved-presets/{preset_id}":      true,
	"/v1/rag/lexical-collections/{collection_id}/documents": true,
	"/v1/rag/lexical-jobs/{job_id}":                         true,
}

// missingLiveOperations returns the sorted vendored "METHOD path" operations the server
// does not serve, except those on deployment-configured paths.
func missingLiveOperations(vendored, served map[string]bool) []string {
	var missing []string
	for operation := range vendored {
		_, path, _ := strings.Cut(operation, " ")
		if !served[operation] && !liveDeploymentConfiguredPaths[path] {
			missing = append(missing, operation)
		}
	}
	slices.Sort(missing)
	return missing
}

// judgeLiveSurface fails on missing vendored operations, or in "warn" mode returns
// them as a GitHub warning annotation.
func judgeLiveSurface(missing []string, gate string) (string, error) {
	if len(missing) == 0 {
		return "", nil
	}
	message := fmt.Sprintf("vendored operations missing from the live server: %q", missing)
	if gate == "warn" {
		return "::warning::" + message, nil
	}
	return "", errors.New(message)
}

func redactCredentials(text string, credentials ...string) string {
	for _, credential := range credentials {
		if credential != "" {
			text = strings.ReplaceAll(text, credential, "[credential]")
		}
	}
	return text
}

func liveRowsFor(plan []liveCheck) []liveRow {
	rows := make([]liveRow, len(plan))
	for index, check := range plan {
		rows[index] = liveRow{name: check.name, status: "passed"}
		if check.skip != "" {
			rows[index] = liveRow{name: check.name, status: "skipped", detail: check.skip}
		}
	}
	return rows
}

func TestLiveDeploymentPlanSkipsOnlyTheProSurfaceCheck(t *testing.T) {
	for tier, skipped := range map[string][]string{"pro": {liveSurfaceCheck}, "enterprise": nil} {
		plan, err := liveDeploymentPlan(tier)
		if err != nil {
			t.Fatal(err)
		}
		if len(plan) != 7 {
			t.Fatalf("%s plan has %d rows, want 7", tier, len(plan))
		}
		var got []string
		for _, check := range plan {
			if check.skip != "" {
				got = append(got, check.name)
			}
		}
		if !slices.Equal(got, skipped) {
			t.Fatalf("%s skips %q, want %q", tier, got, skipped)
		}
	}
	if _, err := liveDeploymentPlan(""); err == nil {
		t.Fatal("an empty tier produced a plan")
	}
}

func TestLiveCensusRejectsMissingFailedAndUnplannedRows(t *testing.T) {
	plan, err := liveDeploymentPlan("pro")
	if err != nil {
		t.Fatal(err)
	}
	valid := liveRowsFor(plan)
	if err := checkLiveCensus(plan, valid); err != nil {
		t.Fatalf("complete census rejected: %v", err)
	}
	replace := func(index int, row liveRow) []liveRow {
		rows := slices.Clone(valid)
		rows[index] = row
		return rows
	}
	cases := map[string][]liveRow{
		"no rows":                {},
		"a check never ran":      valid[:len(valid)-1],
		"a duplicated row":       append(slices.Clone(valid), valid[len(valid)-1]),
		"a failed check":         replace(2, liveRow{name: plan[2].name, status: "failed", detail: "planted"}),
		"an unplanned skip":      replace(2, liveRow{name: plan[2].name, status: "skipped", detail: "IAP"}),
		"a planned skip ran":     replace(1, liveRow{name: plan[1].name, status: "passed"}),
		"a different skip cause": replace(1, liveRow{name: plan[1].name, status: "skipped", detail: "other"}),
	}
	for name, rows := range cases {
		if err := checkLiveCensus(plan, rows); err == nil {
			t.Errorf("%s passed the census", name)
		}
	}
	if err := checkLiveCensus(nil, nil); err == nil {
		t.Error("an empty plan passed the census")
	}
}

func TestLiveFailureDetailRedactsCredentials(t *testing.T) {
	got := redactCredentials("rejected sk-project-secret: sk-project-secret", "sk-project-secret", "")
	if got != "rejected [credential]: [credential]" {
		t.Fatalf("redacted detail = %q", got)
	}
}

func TestMissingLiveOperationsAllowsOnlyTheDeploymentConfiguredPaths(t *testing.T) {
	vendored := map[string]bool{
		"POST /v1/extract":                                           true,
		"GET /v1/preset-suggestions":                                 true,
		"POST /v1/preset-suggestions":                                true,
		"GET /v1/preset-suggestions/saved-presets/{preset_id}":       true,
		"GET /v1/rag/lexical-jobs/{job_id}":                          true,
		"POST /v1/rag/lexical-collections/{collection_id}/documents": true,
	}
	if missing := missingLiveOperations(vendored, map[string]bool{"POST /v1/extract": true}); len(missing) != 0 {
		t.Fatalf("deployment-configured suggestion paths were required: %q", missing)
	}
	missing := missingLiveOperations(vendored, map[string]bool{"GET /v1/preset-suggestions": true})
	if !slices.Equal(missing, []string{"POST /v1/extract"}) {
		t.Fatalf("missing = %q, want only the required extract operation", missing)
	}
}

func TestLiveSurfaceGateWarnsOnlyWhenAsked(t *testing.T) {
	missing := []string{"POST /v1/extract"}
	for _, gate := range []string{"", "fail"} {
		if warning, err := judgeLiveSurface(missing, gate); err == nil || warning != "" {
			t.Errorf("gate %q: warning %q, error %v", gate, warning, err)
		}
	}
	warning, err := judgeLiveSurface(missing, "warn")
	if err != nil || !strings.HasPrefix(warning, "::warning::") {
		t.Errorf("warn gate: warning %q, error %v", warning, err)
	}
	if warning, err := judgeLiveSurface(nil, "warn"); err != nil || warning != "" {
		t.Errorf("complete surface: warning %q, error %v", warning, err)
	}
}
