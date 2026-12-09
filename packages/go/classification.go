package xberg

import "context"

// GetClassificationCapabilities lists the local classification providers available
// to an explicitly signed Pro session. Pass an empty projectID to use the session's project.
func (c *Client) GetClassificationCapabilities(
	ctx context.Context,
	sessionToken string,
	projectID string,
) (*ClassificationCapabilities, error) {
	if err := c.requireKnownTier(TargetPro, "GetClassificationCapabilities"); err != nil {
		return nil, err
	}
	var out ClassificationCapabilities
	spec := requestSpec{
		method: methodGet, path: "/v1/enrich/classification-capabilities", projectID: projectID,
	}
	if err := c.callSessionJSON(ctx, sessionToken, spec, nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}
