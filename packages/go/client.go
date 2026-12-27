package xberg

import (
	"context"
	"fmt"
	"net/http"
	"sync"
	"time"

	"golang.org/x/sync/singleflight"
)

const userAgent = "xberg-io-sdk-go/" + Version

// Target selects which product a [Client] talks to. When unset the tier is
// discovered lazily from GET /healthz before the first tier-specific call.
type Target string

const (
	// TargetEnterprise selects Xberg Enterprise.
	TargetEnterprise Target = "enterprise"
	// TargetPro selects Xberg Pro (requires an explicit base URL).
	TargetPro Target = "pro"
)

// Option configures a Client constructed via New.
type Option func(*clientConfig)

// WithBaseURL sets the base URL of the self-hosted API deployment.
func WithBaseURL(u string) Option {
	return func(c *clientConfig) {
		c.baseURL = u
		c.baseURLSet = true
	}
}

// WithControlPlaneBaseURL sets the origin of the Enterprise control plane,
// which runs as a second binary alongside the data plane. It defaults to the
// data-plane base URL — Pro serves both planes from one binary, so every Pro
// call keeps working untouched.
func WithControlPlaneBaseURL(u string) Option {
	return func(c *clientConfig) {
		c.controlPlaneBaseURL = u
		c.controlPlaneBaseURLSet = true
	}
}

// WithControlPlaneToken sets the bearer credential for Enterprise control-plane requests.
// When omitted, control-plane calls use the configured API key.
func WithControlPlaneToken(token string) Option {
	return func(c *clientConfig) { c.controlPlaneToken = &token }
}

// WithAPIKey sets the bearer token sent on every request.
func WithAPIKey(key string) Option {
	return func(c *clientConfig) { c.apiKey = key }
}

// WithTarget pins the product this client talks to, skipping the /healthz
// capability probe. Pass [TargetEnterprise] or [TargetPro].
func WithTarget(t Target) Option {
	return func(c *clientConfig) { c.target = t }
}

// WithHTTPClient sets a custom *http.Client. Useful for testing or for
// installing transport-level middleware (retries, tracing, etc.).
func WithHTTPClient(httpClient *http.Client) Option {
	return func(c *clientConfig) { c.httpClient = httpClient }
}

// WithUserAgent overrides the default User-Agent header.
func WithUserAgent(ua string) Option {
	return func(c *clientConfig) { c.userAgent = ua }
}

// WithTimeout sets a per-request timeout that wraps the caller's context for
// every HTTP call. Zero or negative values disable the wrapper (the caller's
// context governs the deadline).
func WithTimeout(d time.Duration) Option {
	return func(c *clientConfig) { c.timeout = d }
}

// WithRetries sets the maximum number of automatic retry attempts. Default: 0.
// [Client.WaitForJob], [Client.WaitForJobs] and [Client.CancelJob] handle 429
// responses within their operation deadlines independently of this setting.
// Retries honor Retry-After as a minimum. Batch status reads, keyed extraction,
// reads, and PUT and DELETE without If-Match may retry 502, 503 and 504. Other
// writes need [WithRetryNonIdempotent] to retry those statuses, or a lost
// response after the request was sent. A failure to connect is retried for them,
// except for unkeyed extraction, redaction, session rebinding and one-time writes.
// [Client.PutLocalUpload] is retried only on 429 or a failure to connect. A 408 is terminal.
func WithRetries(n int) Option {
	return func(c *clientConfig) { c.retries = n }
}

// WithRetryNonIdempotent extends [WithRetries] to POST, PATCH and If-Match
// requests that fail with 502, 503 or 504 or lose the response. It is off by
// default because the server may have accepted the submission already — a
// retried extraction can create a second job, and a replayed If-Match write
// fails with [PreconditionFailedError] because the version moved. Enable it
// only when repeating the operation is acceptable. It never repeats
// [Client.PutLocalUpload], whose token works once.
func WithRetryNonIdempotent(enabled bool) Option {
	return func(c *clientConfig) { c.retryNonIdempotent = enabled }
}

type clientConfig struct {
	baseURL                string
	baseURLSet             bool
	controlPlaneBaseURL    string
	controlPlaneBaseURLSet bool
	apiKey                 string
	controlPlaneToken      *string
	userAgent              string
	httpClient             *http.Client
	timeout                time.Duration
	retries                int
	retryNonIdempotent     bool
	target                 Target
}

const defaultHTTPClientTimeout = 30 * time.Second

// Client is the dual-target client for Xberg Enterprise and Xberg Pro. One
// Client speaks to either product: the shared surface (extraction, jobs, audit,
// curated presets, RAG) is written once, and tier-specific methods are
// capability-gated against the connected instance's tier (an explicit
// [WithTarget], else probed from GET /healthz).
type Client struct {
	cfg clientConfig

	tierMu     sync.Mutex
	tierProbed bool
	probedTier string
	tierGroup  singleflight.Group

	jobPollCooldown   requestCooldown
	jobCancelCooldown requestCooldown
}

// New constructs a Client. Both products are self-hosted, so callers must pass
// [WithBaseURL] with the deployment's data-plane URL.
func New(opts ...Option) (*Client, error) {
	cfg := clientConfig{
		userAgent: userAgent,
		httpClient: &http.Client{
			Timeout: defaultHTTPClientTimeout,
		},
	}
	for _, opt := range opts {
		opt(&cfg)
	}
	if err := resolveBaseURL(&cfg); err != nil {
		return nil, err
	}
	if err := resolveControlPlaneBaseURL(&cfg); err != nil {
		return nil, err
	}
	return &Client{cfg: cfg}, nil
}

// resolveBaseURL enforces the base-URL policy for both self-hosted products.
func resolveBaseURL(cfg *clientConfig) error {
	if cfg.baseURLSet {
		if cfg.baseURL == "" {
			return fmt.Errorf("xberg: base URL must not be empty")
		}
		return nil
	}
	return fmt.Errorf("xberg: no default base URL; pass WithBaseURL pointing at your deployment")
}

// resolveControlPlaneBaseURL defaults the control-plane origin to the data-plane
// one. Enterprise runs the control plane (projects, API keys, integrations, RAG
// config, members, invitations, managed webhooks, usage, analytics, billing) as
// a second binary on its own origin; Pro serves it from the same one. The
// default therefore has to be the data-plane base URL, exactly as the console's
// NEXT_PUBLIC_BACKEND_API_URL is same-origin unless set — anything else would
// break every Pro control-plane call the moment this option existed.
func resolveControlPlaneBaseURL(cfg *clientConfig) error {
	if !cfg.controlPlaneBaseURLSet {
		cfg.controlPlaneBaseURL = cfg.baseURL
		return nil
	}
	if cfg.controlPlaneBaseURL == "" {
		return fmt.Errorf("xberg: control-plane base URL must not be empty")
	}
	return nil
}

// HTTPClient returns the underlying *http.Client. Useful for tests that need
// to inspect the configured transport.
func (c *Client) HTTPClient() *http.Client { return c.cfg.httpClient }

// BaseURL returns the configured base URL.
func (c *Client) BaseURL() string { return c.cfg.baseURL }

// ControlPlaneBaseURL returns the origin of Enterprise control-plane requests.
// It is the same as [Client.BaseURL] unless
// [WithControlPlaneBaseURL] was given.
func (c *Client) ControlPlaneBaseURL() string { return c.cfg.controlPlaneBaseURL }

// Target returns the explicitly configured target, or the empty [Target] when
// the tier is discovered lazily from GET /healthz.
func (c *Client) Target() Target { return c.cfg.target }

// authorize attaches User-Agent + Authorization headers to a request.
//
// This is exported only via the per-operation wrappers; kept package-private so
// it cannot be misused by callers.
func (c *Client) authorize(_ context.Context, req *http.Request) error {
	if c.cfg.userAgent != "" {
		req.Header.Set("User-Agent", c.cfg.userAgent)
	}
	if c.cfg.apiKey != "" {
		req.Header.Set("Authorization", "Bearer "+c.cfg.apiKey)
	}
	return nil
}

// resolveTier returns the effective tier: an explicit [WithTarget] if set,
// otherwise the value probed once from GET /healthz and cached thereafter.
//
// Concurrent callers racing an unset [WithTarget] share a single in-flight
// probe via singleflight rather than serializing behind a mutex held across
// the HTTP round trip. Each caller can stop waiting independently of the
// bounded probe. Only a recognized tier is cached. A failed request or an
// invalid /healthz response leaves tier discovery available for the next call.
func (c *Client) resolveTier(ctx context.Context) (string, error) {
	if c.cfg.target != "" {
		return string(c.cfg.target), nil
	}
	if tier, ok := c.cachedTier(); ok {
		return tier, nil
	}
	if err := ctx.Err(); err != nil {
		return "", err
	}
	probe := c.tierGroup.DoChan("tier", func() (any, error) {
		if tier, ok := c.cachedTier(); ok {
			return tier, nil
		}
		probeCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), defaultHTTPClientTimeout)
		defer cancel()
		return c.probeTier(probeCtx)
	})
	var result singleflight.Result
	select {
	case <-ctx.Done():
		return "", ctx.Err()
	case result = <-probe:
	}
	if result.Err != nil {
		return "", result.Err
	}
	tier, ok := result.Val.(string)
	if !ok {
		return "", fmt.Errorf("xberg: tier probe returned unexpected type %T", result.Val)
	}
	return tier, nil
}

// cachedTier returns the previously probed tier, if any.
func (c *Client) cachedTier() (string, bool) {
	c.tierMu.Lock()
	defer c.tierMu.Unlock()
	return c.probedTier, c.tierProbed
}

// probeTier issues GET /healthz and validates the reported tier. tierMu is
// only held to read or write the cached fields, never across the request.
func (c *Client) probeTier(ctx context.Context) (string, error) {
	var health struct {
		Tier string `json:"tier"`
	}
	spec := requestSpec{method: methodGet, path: "/healthz"}
	if err := c.doJSON(ctx, spec, &health); err != nil {
		return "", fmt.Errorf("xberg: probing tier: %w", err)
	}
	if !isRecognisedTier(health.Tier) {
		if health.Tier == "" {
			return "", fmt.Errorf("xberg: healthz response did not report a tier")
		}
		return "", fmt.Errorf("xberg: healthz reported unrecognized tier %q", health.Tier)
	}
	c.tierMu.Lock()
	c.tierProbed = true
	c.probedTier = health.Tier
	c.tierMu.Unlock()
	return health.Tier, nil
}

// isRecognisedTier reports whether tier is one of the values the Enterprise
// and Pro healthz responses actually use.
func isRecognisedTier(tier string) bool {
	switch Target(tier) {
	case TargetEnterprise, TargetPro:
		return true
	default:
		return false
	}
}

// requireTier returns a [TierError] when the connected tier does not match the
// tier a method requires, without issuing the underlying (wrong-tier) request.
func (c *Client) requireTier(ctx context.Context, required Target, method string) error {
	tier, err := c.resolveTier(ctx)
	if err != nil {
		return err
	}
	if tier != string(required) {
		actual := tier
		if actual == "" {
			actual = "unknown"
		}
		return &TierError{Method: method, Required: string(required), Actual: actual}
	}
	return nil
}

// requireKnownTier rejects a known mismatch without a discovery request.
func (c *Client) requireKnownTier(required Target, operation string) error {
	tier := string(c.cfg.target)
	if tier == "" {
		tier, _ = c.cachedTier()
	}
	if tier != "" && tier != string(required) {
		return &TierError{Method: operation, Required: string(required), Actual: tier}
	}
	return nil
}
