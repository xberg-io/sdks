package xberg

import (
	"io"
	"time"

	"github.com/google/uuid"
)

// JobResponse is the previous name of [ExtractionJobResponse].
//
// ~keep The upstream schema was renamed JobResponse -> ExtractionJobResponse,
// which renamed the generated type with it. This alias keeps code written
// against the old exported name compiling. Prefer ExtractionJobResponse.
type JobResponse = ExtractionJobResponse

// DeleteProjectParams holds the optional erase flag for Enterprise project
// deletion. ~keep The backend generator omits the parameter struct when Pro
// declares the same operation ID, so preserve the exported type here.
type DeleteProjectParams struct {
	// Erase permanently removes the project's content.
	Erase *bool `form:"erase,omitempty" json:"erase,omitempty"`
}

// JobStatusCompletedWithErrors marks a finished Pro job whose result lists the
// structured fields that failed the schema. It is a successful terminal state,
// like [JobStatusPartialSuccess].
//
// ~keep Declared here because only the Pro spec has the value and [JobStatus] is
// generated from the Enterprise one. Remove it once that spec generates the constant.
const JobStatusCompletedWithErrors JobStatus = "completed_with_errors"

// terminalJobStatuses lists the statuses for which the server will produce no
// further updates. WaitForJob polls until one of these is observed. The
// [JobStatus] values are defined by the generated Enterprise schema set, except
// [JobStatusCompletedWithErrors].
var terminalJobStatuses = map[JobStatus]struct{}{
	JobStatusCompleted:           {},
	JobStatusPartialSuccess:      {},
	JobStatusCompletedWithErrors: {},
	JobStatusFailed:              {},
	JobStatusCancelled:           {},
}

// IsTerminalStatus reports whether the status will produce no further updates.
func IsTerminalStatus(status JobStatus) bool {
	_, ok := terminalJobStatuses[status]
	return ok
}

// knownJobStatus accepts the generated Enterprise values and the terminal one only Pro has.
func knownJobStatus(status JobStatus) bool {
	return status.Valid() || IsTerminalStatus(status)
}

// BackoffKind selects the polling backoff strategy used by [Client.WaitForJob].
type BackoffKind int

const (
	// BackoffExponential doubles the poll interval each cycle (capped).
	BackoffExponential BackoffKind = iota
	// BackoffConstant keeps the poll interval fixed.
	BackoffConstant
)

// WaitOptions configures [Client.WaitForJob]. Zero-value fields fall back to
// sensible defaults (5 minute timeout, 1 second interval, exponential backoff).
type WaitOptions struct {
	Timeout      time.Duration
	PollInterval time.Duration
	Backoff      BackoffKind
}

// ExtractOptions configures a single call to [Client.Extract] or
// [Client.ExtractBatch]: the extraction pipeline configuration and an
// optional webhook for async delivery of job-completion events. Either field
// may be nil; a nil Webhook omits the multipart "webhook" part entirely,
// rather than sending an empty one.
type ExtractOptions struct {
	// DocumentIDs associates files with Enterprise document lineages. When non-nil,
	// it must contain one entry per file; nil entries omit lineage. Duplicate
	// filenames must carry identical IDs. Pro rejects non-nil IDs before reading files.
	DocumentIDs []*uuid.UUID

	Extraction *ExtractionOptions
	Webhook    *WebhookConfig

	// Configs carries one optional per-file extraction override per document,
	// positionally parallel to the files passed to [Client.Extract] or
	// [Client.ExtractBatch]. When non-empty it must have exactly len(files)
	// entries; a nil entry means "no override for that document". Each override
	// is sent as a "config-<filename>" JSON part, and the server resolves it
	// against Extraction.ExtractionConfig, any preset and the project default —
	// nothing is merged client-side.
	//
	// Because the part is keyed on the filename, two documents submitted under
	// the same filename cannot carry different overrides; that combination is
	// rejected before any bytes are sent rather than silently dropping one.
	Configs []*FileExtractionConfig
}

// ExtractKeyedOptions configures [Client.ExtractKeyed]. Webhooks and document
// lineage are not accepted on the keyed route, so only the shared extraction
// options and per-file overrides are carried; both behave as in [ExtractOptions].
type ExtractKeyedOptions struct {
	Extraction *ExtractionOptions
	Configs    []*FileExtractionConfig
}

// ExtractAndWaitOptions configures [Client.ExtractAndWait].
type ExtractAndWaitOptions struct {
	Extract *ExtractOptions
	Wait    *WaitOptions
}

// FileSource describes a file to upload as a multipart part. Reader is read
// in full; Name is used for Content-Disposition and Content-Type sniffing.
type FileSource struct {
	Name   string
	Reader io.Reader
}
