package xberg

import "context"

// GetClassificationCapabilities lists the local classification providers available
// to an explicitly signed Pro session. Pass an empty projectID to use the session's project.
func (c *Client) GetClassificationCapabilities(
	ctx context.Context,
	sessionToken string,
	projectID string,
) (*ClassificationCapabilities, error) {
	return c.enrichCapabilities(ctx, "GetClassificationCapabilities", "/v1/enrich/classification-capabilities", sessionToken, projectID)
}

// GetCaptioningCapabilities lists the local captioning providers available to an
// explicitly signed Pro session (GET /v1/enrich/captioning-capabilities). Pass an
// empty projectID to use the session's project. Pro only.
func (c *Client) GetCaptioningCapabilities(
	ctx context.Context,
	sessionToken string,
	projectID string,
) (*ClassificationCapabilities, error) {
	return c.enrichCapabilities(ctx, "GetCaptioningCapabilities", "/v1/enrich/captioning-capabilities", sessionToken, projectID)
}

func (c *Client) enrichCapabilities(
	ctx context.Context, operation, path, sessionToken, projectID string,
) (*ClassificationCapabilities, error) {
	if err := c.requireKnownTier(TargetPro, operation); err != nil {
		return nil, err
	}
	var out ClassificationCapabilities
	spec := requestSpec{method: methodGet, path: path, projectID: projectID}
	if err := c.callSessionJSON(ctx, sessionToken, spec, nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}
