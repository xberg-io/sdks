package xberg

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"math/rand/v2"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"
)

const (
	contentTypeJSON     = "application/json"
	acceptAny           = "*/*"
	maxRetryBackoff     = 30 * time.Second
	initialRetryBackoff = 250 * time.Millisecond
	retryBackoffFactor  = 2
	maxRetryJitter      = 100 * time.Millisecond
)

// HTTP method constants. Extracted to satisfy goconst and keep the typed
// helpers locally consistent — no method literal should appear inline in
// a request body elsewhere in this package.
const (
	methodGet    = "GET"
	methodPost   = "POST"
	methodPut    = "PUT"
	methodPatch  = "PATCH"
	methodDelete = "DELETE"
)

// requestSpec describes a single HTTP request issued by the typed helpers
// below. Body is nil for GET; bodyContentType is required when Body is set.
// An empty accept requests JSON.
type requestSpec struct {
	method          string
	path            string
	body            io.Reader
	bodyContentType string
	accept          string
	projectID       string
	skipProProject  bool
	// proProject applies the WithProProject selection to a route the path rules leave unscoped.
	proProject bool
	// collectionID, when set, is sent as the X-Collection-ID header.
	collectionID string
	// cursorPagination sends X-Rooms-Pagination: cursor.
	cursorPagination bool
	rewindBody       func() (io.Reader, error)
	retrySafe        bool
	cooldown         *requestCooldown
	// ifMatch, when set, is sent verbatim as the If-Match header.
	ifMatch string
	// idempotencyKey, when set, is sent verbatim as the Idempotency-Key header.
	idempotencyKey        string
	registrationAttemptID string
	// anonymous sends no credential header and no cookie for routes that take no credential.
	anonymous      bool
	bearerOverride string
	redactionMode  string
	responseHeader *http.Header
	// isolateSession keeps signed routes on the configured origin without using ambient cookies.
	isolateSession bool
	// noConnectionRetry preserves an ambiguous write outcome when the response was lost.
	noConnectionRetry bool
	// noUncertainRetry allows retries only when the server rejected the write before admission.
	noUncertainRetry bool
	// retryRequiresOptIn prevents a one-time mutation from inheriting gateway retries for its method.
	retryRequiresOptIn bool
	// singleUse marks a request that spends a one-use capability: a replay is refused and
	// would hide the first error, so not even WithRetryNonIdempotent repeats one that was sent.
	singleUse bool
}

// doJSON executes spec, decodes a 2xx JSON response into out, and maps
// non-2xx responses to typed error values. out may be nil when the caller
// only cares about the status code.
func (c *Client) doJSON(ctx context.Context, spec requestSpec, out any) error {
	body, err := c.do(ctx, spec)
	if err != nil {
		return err
	}
	defer closeQuietly(body)
	if out == nil {
		if _, copyErr := io.Copy(io.Discard, body); copyErr != nil {
			return fmt.Errorf("xberg: discarding response body: %w", copyErr)
		}
		return nil
	}
	if err := json.NewDecoder(body).Decode(out); err != nil {
		if errors.Is(err, io.EOF) {
			// A 2xx response with an empty body (204 No Content, or a 200 that
			// simply carries nothing) has nothing to decode into out. Leave out
			// at its zero value rather than surfacing io.EOF as a decode error —
			// any future no-content operation hits this same path.
			return nil
		}
		return fmt.Errorf("xberg: decoding response: %w", err)
	}
	return nil
}

// getJSON issues a GET to path and decodes the 2xx JSON response into out.
func (c *Client) getJSON(ctx context.Context, path string, out any) error {
	return c.doJSON(ctx, requestSpec{method: methodGet, path: path}, out)
}

// getBytes issues a GET to path and returns the raw 2xx response body. Used by
// the endpoints that serve opaque bytes rather than JSON (preset samples,
// integration document downloads).
func (c *Client) getBytes(ctx context.Context, path string) ([]byte, error) {
	body, err := c.do(ctx, requestSpec{method: methodGet, path: path, accept: acceptAny})
	if err != nil {
		return nil, err
	}
	defer closeQuietly(body)
	data, err := io.ReadAll(body)
	if err != nil {
		return nil, fmt.Errorf("xberg: reading response body: %w", err)
	}
	return data, nil
}

// rawGet issues a GET to path and returns the 2xx JSON body undecoded. Used by
// the endpoints whose spec response is an inline (unnamed) schema, for which
// there is no generated model to decode into.
func (c *Client) rawGet(ctx context.Context, path string) (json.RawMessage, error) {
	var out json.RawMessage
	if err := c.getJSON(ctx, path, &out); err != nil {
		return nil, err
	}
	return out, nil
}

// rawSend issues method to path with an optional JSON body and returns the 2xx
// JSON body undecoded, for the same reason as [Client.rawGet].
func (c *Client) rawSend(ctx context.Context, method, path string, body any) (json.RawMessage, error) {
	var out json.RawMessage
	if err := c.callJSON(ctx, method, path, body, &out); err != nil {
		return nil, err
	}
	return out, nil
}

// callJSON issues method to path with an optional JSON-encoded body and decodes
// the 2xx JSON response into out. A nil body sends no request payload; a nil out
// discards the response body. Bodies are buffered so retries can rewind them.
func (c *Client) callJSON(ctx context.Context, method, path string, body, out any) error {
	spec, err := withJSONBody(requestSpec{method: method, path: path}, body)
	if err != nil {
		return err
	}
	return c.doJSON(ctx, spec, out)
}

// callSessionJSON sends the supplied human bearer for this call only.
func (c *Client) callSessionJSON(ctx context.Context, sessionToken string, spec requestSpec, body, out any) error {
	if strings.TrimSpace(sessionToken) == "" {
		return fmt.Errorf("xberg: session token must not be blank")
	}
	spec.bearerOverride = sessionToken
	spec.isolateSession = true
	spec, err := withJSONBody(spec, body)
	if err != nil {
		return err
	}
	return c.doJSON(ctx, spec, out)
}

// withJSONBody attaches body to spec as a buffered, rewindable JSON payload. A
// nil body leaves spec unchanged.
func withJSONBody(spec requestSpec, body any) (requestSpec, error) {
	if body == nil {
		return spec, nil
	}
	encoded, err := json.Marshal(body)
	if err != nil {
		return spec, fmt.Errorf("xberg: encoding request body: %w", err)
	}
	spec.body = bytes.NewReader(encoded)
	spec.bodyContentType = contentTypeJSON
	spec.rewindBody = func() (io.Reader, error) { return bytes.NewReader(encoded), nil }
	return spec, nil
}

// do executes spec and returns the response body for 2xx responses. The
// caller MUST close the returned reader.
func (c *Client) do(ctx context.Context, spec requestSpec) (io.ReadCloser, error) {
	var scopeErr error
	spec, scopeErr = c.applyProProject(ctx, spec)
	if scopeErr != nil {
		return nil, scopeErr
	}
	if _, hasDeadline := ctx.Deadline(); !hasDeadline {
		spec.cooldown = nil
	}
	genericRetries := 0
	for attempt := 0; ; attempt++ {
		if err := ctx.Err(); err != nil {
			return nil, err
		}
		body, suggested, err := c.doOnce(ctx, spec, attempt)
		if err == nil {
			return body, nil
		}
		if !c.shouldRetry(spec, err) || ctx.Err() != nil {
			return nil, err
		}
		var rateLimit *RateLimitError
		sharedRateLimit := spec.cooldown != nil && errors.As(err, &rateLimit)
		if !sharedRateLimit {
			if genericRetries >= c.cfg.retries {
				return nil, err
			}
			genericRetries++
		}
		if spec.body != nil && spec.rewindBody == nil {
			return nil, err
		}
		if !sharedRateLimit {
			if err := waitDelay(ctx, nextBackoff(attempt, suggested)); err != nil {
				return nil, err
			}
		}
		if spec.body != nil {
			rewound, rewindErr := spec.rewindBody()
			if rewindErr != nil {
				return nil, fmt.Errorf("xberg: rewinding body for retry: %w", rewindErr)
			}
			spec.body = rewound
		}
	}
}

func waitDelay(ctx context.Context, delay time.Duration) error {
	if delay > 0 {
		timer := time.NewTimer(delay)
		defer timer.Stop()
		select {
		case <-ctx.Done():
		case <-timer.C:
		}
	}
	return ctx.Err()
}

// doOnce performs a single HTTP round-trip without retries. When a per-call
// timeout is configured, the cancel function is attached to the response body
// (2xx) or invoked immediately on failure — we cannot defer it here because
// 2xx body reads happen after this call returns.
func (c *Client) doOnce(ctx context.Context, spec requestSpec, attempt int) (io.ReadCloser, time.Duration, error) {
	if spec.cooldown != nil {
		if err := spec.cooldown.wait(ctx, retryJitter()); err != nil {
			return nil, 0, err
		}
	}
	cancel := func() {}
	if c.cfg.timeout > 0 {
		ctx, cancel = context.WithTimeout(ctx, c.cfg.timeout)
	}
	return c.doOnceWithCancel(ctx, spec, attempt, cancel)
}

// doOnceWithCancel executes the round-trip; cancel is called once the caller
// has finished reading the response body (2xx) or immediately on failure.
func (c *Client) doOnceWithCancel(
	ctx context.Context,
	spec requestSpec,
	attempt int,
	cancel context.CancelFunc,
) (io.ReadCloser, time.Duration, error) {
	url := c.urlFor(spec.path)
	req, err := http.NewRequestWithContext(ctx, spec.method, url, spec.body)
	if err != nil {
		cancel()
		return nil, 0, fmt.Errorf("xberg: building request: %w", err)
	}
	setRequestHeaders(req, spec)
	if err := c.authorize(ctx, req); err != nil {
		cancel()
		return nil, 0, err
	}
	if spec.bearerOverride != "" {
		req.Header.Set("Authorization", "Bearer "+spec.bearerOverride)
	}
	httpClient := c.cfg.httpClient
	if spec.isolateSession {
		httpClient = isolatedSessionHTTPClient(httpClient)
	}
	if spec.anonymous {
		httpClient = anonymousHTTPClient(httpClient, req)
	}
	resp, err := httpClient.Do(req)
	if err != nil {
		cancel()
		return nil, 0, &ConnectionError{Method: spec.method, URL: url, Cause: err}
	}
	if resp.StatusCode >= 200 && resp.StatusCode < 300 {
		if spec.responseHeader != nil {
			*spec.responseHeader = resp.Header.Clone()
		}
		return &cancellingReadCloser{rc: resp.Body, cancel: cancel}, 0, nil
	}
	defer closeQuietly(resp.Body)
	defer cancel()
	// ~keep Share the server hint before reading an error body that may stall or truncate.
	if spec.cooldown != nil && resp.StatusCode == http.StatusTooManyRequests {
		spec.cooldown.extend(retryBackoffFloor(attempt, parseRetryAfter(resp.Header)))
	}
	body, readErr := io.ReadAll(resp.Body)
	if readErr != nil {
		readErr = fmt.Errorf("xberg: reading error response body: %w", readErr)
		if resp.StatusCode == http.StatusTooManyRequests {
			rateLimit := classifyHTTPError(resp.StatusCode, nil, resp.Header)
			return nil, parseRetryAfter(resp.Header), errors.Join(rateLimit, readErr)
		}
		return nil, 0, readErr
	}
	return nil, parseRetryAfter(resp.Header), classifyHTTPError(resp.StatusCode, body, resp.Header)
}

func setRequestHeaders(req *http.Request, spec requestSpec) {
	if spec.bodyContentType != "" {
		req.Header.Set("Content-Type", spec.bodyContentType)
	}
	accept := spec.accept
	if accept == "" {
		accept = contentTypeJSON
	}
	req.Header.Set("Accept", accept)
	if spec.projectID != "" {
		req.Header.Set("X-Project-ID", spec.projectID)
	}
	if spec.collectionID != "" {
		req.Header.Set("X-Collection-ID", spec.collectionID)
	}
	if spec.cursorPagination {
		req.Header.Set("X-Rooms-Pagination", "cursor")
	}
	if spec.redactionMode != "" {
		req.Header.Set("X-Xberg-Redaction-Mode", spec.redactionMode)
	}
	if spec.ifMatch != "" {
		req.Header.Set("If-Match", spec.ifMatch)
	}
	if spec.idempotencyKey != "" {
		req.Header.Set("Idempotency-Key", spec.idempotencyKey)
	}
	if spec.registrationAttemptID != "" {
		req.Header.Set("X-Xberg-Registration-Attempt", spec.registrationAttemptID)
	}
}

func isolatedSessionHTTPClient(httpClient *http.Client) *http.Client {
	isolated := *httpClient
	isolated.Jar = nil
	isolated.CheckRedirect = func(_ *http.Request, _ []*http.Request) error { return http.ErrUseLastResponse }
	return &isolated
}

// anonymousHTTPClient strips every credential header from req and returns a
// copy of httpClient without its cookie jar, so a route that takes no
// credential receives none of the caller's session cookies either.
func anonymousHTTPClient(httpClient *http.Client, req *http.Request) *http.Client {
	for _, name := range []string{"Authorization", "Cookie", "Proxy-Authorization", "X-Api-Key"} {
		req.Header.Del(name)
	}
	anonymous := *httpClient
	anonymous.Jar = nil
	return &anonymous
}

// urlFor concatenates baseURL and path, normalising a single slash boundary.
func (c *Client) urlFor(path string) string {
	base := strings.TrimRight(c.cfg.baseURL, "/")
	if !strings.HasPrefix(path, "/") {
		path = "/" + path
	}
	return base + path
}

// shouldRetry applies method and operation safety checks after classifying the error.
func (c *Client) shouldRetry(spec requestSpec, err error) bool {
	if !IsRetryable(err) {
		return false
	}
	var rate *RateLimitError
	if errors.As(err, &rate) {
		return true
	}
	if spec.noUncertainRetry {
		return false
	}
	var conn *ConnectionError
	if errors.As(err, &conn) {
		if spec.noConnectionRetry ||
			(spec.method == methodPost && isExtractionSubmission(spec.path) && spec.idempotencyKey == "") {
			return false
		}
		if neverSent(conn.Cause) {
			return true
		}
	}
	if spec.singleUse {
		return false
	}
	// ~keep If-Match on a read cannot hide an applied write, so only conditional writes need the opt-in.
	conditionalWrite := spec.ifMatch != "" && spec.method != methodGet
	return spec.retrySafe || spec.idempotencyKey != "" || c.cfg.retryNonIdempotent ||
		(!spec.retryRequiresOptIn && !conditionalWrite && isIdempotentMethod(spec.method))
}

// neverSent reports a failure to open the connection, so no request bytes left the client.
func neverSent(err error) bool {
	// A proxy wraps the refused dial in a "proxyconnect" operation.
	var op *net.OpError
	for errors.As(err, &op) {
		if op.Op == "dial" {
			return true
		}
		err = op.Err
	}
	return false
}

// isIdempotentMethod reports whether repeating method is safe by HTTP
// semantics (RFC 9110 section 9.2.2).
func isIdempotentMethod(method string) bool {
	switch method {
	case http.MethodGet, http.MethodHead, http.MethodOptions, http.MethodPut, http.MethodDelete:
		return true
	default:
		return false
	}
}

// retryBackoffFloor caps only the client's own backoff. A positive server
// delay remains a minimum even when it exceeds that cap.
func retryBackoffFloor(attempt int, suggested time.Duration) time.Duration {
	delay := initialRetryBackoff
	for i := 0; i < attempt && delay < maxRetryBackoff; i++ {
		delay = min(delay*retryBackoffFactor, maxRetryBackoff)
	}
	return max(delay, suggested)
}

func retryJitter() time.Duration {
	return rand.N(maxRetryJitter) //nolint:gosec // Use non-cryptographic jitter for retry timing.
}

func nextBackoff(attempt int, suggested time.Duration) time.Duration {
	delay := retryBackoffFloor(attempt, suggested)
	return delay + min(retryJitter(), math.MaxInt64-delay)
}

// closeQuietly closes c, swallowing the error. We intentionally drop the
// error: the caller has already obtained the data it needs from the response,
// and a Close failure on read is not actionable.
func closeQuietly(c io.Closer) {
	if c == nil {
		return
	}
	if err := c.Close(); err != nil {
		_ = err
	}
}

// cancellingReadCloser wraps a response body so the per-request cancel func
// fires when the body is closed. This keeps short-lived contexts attached to
// streaming bodies without leaking goroutines.
type cancellingReadCloser struct {
	rc     io.ReadCloser
	cancel context.CancelFunc
}

func (c *cancellingReadCloser) Read(p []byte) (int, error) { return c.rc.Read(p) }

func (c *cancellingReadCloser) Close() error {
	err := c.rc.Close()
	if c.cancel != nil {
		c.cancel()
	}
	return err
}

// ~keep Escaped dot segments remain identifiers rather than proxy/server path navigation.
func escapePathSegment(value string) string {
	if value == "." {
		return "%2E"
	}
	if value == ".." {
		return "%2E%2E"
	}
	return url.PathEscape(value)
}
