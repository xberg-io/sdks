package xberg

import "context"

const textRedactionPath = "/v1/enrich/redact"

// TextRedactionOptions selects the project and optional signed human session for RedactText.
// An empty ProjectID uses the credential's project. An empty SessionToken uses the configured API key.
type TextRedactionOptions struct {
	ProjectID    string
	SessionToken string
}

// GetTextRedactionCapabilities checks whether an Enterprise project accepts standalone
// text redaction. It requires an explicit signed human session. Pass an empty projectID
// to use the session's default project.
func (c *Client) GetTextRedactionCapabilities(
	ctx context.Context,
	sessionToken string,
	projectID string,
) (*TextRedactionCapabilities, error) {
	if err := c.requireKnownTier(TargetEnterprise, "GetTextRedactionCapabilities"); err != nil {
		return nil, err
	}
	var out TextRedactionCapabilities
	spec := requestSpec{method: methodGet, path: textRedactionPath, projectID: projectID}
	if err := c.callSessionJSON(ctx, sessionToken, spec, nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// RedactText synchronously redacts plain text using local patterns and optional
// literal terms on a supported Enterprise deployment. Pass nil options to use
// the client's project API key. Inspect the result before sharing it.
func (c *Client) RedactText(
	ctx context.Context,
	body RedactTextRequest,
	opts *TextRedactionOptions,
) (*RedactTextResponse, error) {
	if err := c.requireKnownTier(TargetEnterprise, "RedactText"); err != nil {
		return nil, err
	}
	var out RedactTextResponse
	spec := requestSpec{method: methodPost, path: textRedactionPath, isolateSession: true, noConnectionRetry: true}
	if opts != nil {
		spec.projectID = opts.ProjectID
		if opts.SessionToken != "" {
			spec.redactionMode = "signed-session"
			if err := c.callSessionJSON(ctx, opts.SessionToken, spec, body, &out); err != nil {
				return nil, err
			}
			return &out, nil
		}
	}
	spec, err := withJSONBody(spec, body)
	if err != nil {
		return nil, err
	}
	if err := c.doJSON(ctx, spec, &out); err != nil {
		return nil, err
	}
	return &out, nil
}
