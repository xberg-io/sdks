package xberg

import (
	"context"
	"net/url"
	"strconv"
)

// This file holds the Pro-only surface — authentication and the control plane
// (projects, API keys, integrations, per-project RAG configuration). Every
// method is capability-gated: it verifies the connected instance is the Pro
// tier (an explicit [WithTarget], or probed from GET /healthz) and returns a
// [TierError] rather than issuing a request that would 404 on Enterprise.
//
// Saved presets used to live here. They are declared by both specs — only the
// route spelling differs — so they moved to saved_presets.go and are no longer
// tier-gated.

// projectsPath is the root of the Pro control plane. Projects own API keys,
// integrations and RAG configuration, so every control-plane route below is
// nested under it.
const projectsPath = "/v1/projects"

// projectPath renders a project-scoped route, escaping the project ID. suffix
// is appended verbatim and must already start with "/" when non-empty.
func projectPath(projectID, suffix string) string {
	return projectsPath + "/" + escapePathSegment(projectID) + suffix
}

// integrationPath renders an integration-scoped route nested under a project.
// suffix is appended verbatim and must already start with "/" when non-empty.
func integrationPath(projectID, integrationID, suffix string) string {
	return projectPath(projectID, "/integrations/"+escapePathSegment(integrationID)+suffix)
}

// -- auth ---------------------------------------------------------------------

// ProHealthz returns Pro liveness and coarse license/capability state, not dependency readiness. ~keep
func (c *Client) ProHealthz(ctx context.Context) (*ProHealthResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProHealthz"); err != nil {
		return nil, err
	}
	var out ProHealthResponse
	if err := c.getJSON(ctx, "/healthz", &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// AuthConfig fetches the instance's accepted auth methods (GET /auth/config).
// Pro only.
func (c *Client) AuthConfig(ctx context.Context) (*AuthConfigResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "AuthConfig"); err != nil {
		return nil, err
	}
	var out AuthConfigResponse
	if err := c.getJSON(ctx, "/auth/config", &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// Login exchanges a verified OIDC ID token for a Pro session JWT
// (POST /auth/login). Pro only.
func (c *Client) Login(ctx context.Context, body LoginRequest) (*LoginResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "Login"); err != nil {
		return nil, err
	}
	var out LoginResponse
	if err := c.callJSON(ctx, methodPost, "/auth/login", body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// -- license ------------------------------------------------------------------

// GetLicenseInfo reports the instance's license state (GET /v1/license):
// licensee, license ID, plan, expiry, grace window and days remaining. The API
// process re-evaluates it hourly rather than snapshotting it at boot, so the
// answer can change without a restart. Requires an admin API key or an admin
// session. Pro only.
func (c *Client) GetLicenseInfo(ctx context.Context) (*LicenseInfoResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "GetLicenseInfo"); err != nil {
		return nil, err
	}
	var out LicenseInfoResponse
	if err := c.getJSON(ctx, "/v1/license", &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// -- projects -----------------------------------------------------------------

// ListProjects lists the projects visible to the caller
// (GET /v1/projects, paginated). A non-positive limit or offset is omitted
// from the query string, leaving the server's default. Pro only.
func (c *Client) ListProjects(ctx context.Context, limit, offset int) (*ListProjectsResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ListProjects"); err != nil {
		return nil, err
	}
	var out ListProjectsResponse
	if err := c.getJSON(ctx, projectsPath+pageQuery(limit, offset), &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// CreateProject creates a project (POST /v1/projects). Pro only.
func (c *Client) CreateProject(ctx context.Context, body CreateProjectRequest) (*ProjectResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "CreateProject"); err != nil {
		return nil, err
	}
	var out ProjectResponse
	if err := c.callJSON(ctx, methodPost, projectsPath, body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProGetProject reads a live project visible to the caller. Pro only.
func (c *Client) ProGetProject(ctx context.Context, projectID string) (*ProjectResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProGetProject"); err != nil {
		return nil, err
	}
	var out ProjectResponse
	if err := c.getJSON(ctx, projectPath(projectID, ""), &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProUpdateProject renames a project. Pro only.
func (c *Client) ProUpdateProject(ctx context.Context, projectID string, body UpdateProjectRequest) (*ProjectResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProUpdateProject"); err != nil {
		return nil, err
	}
	var out ProjectResponse
	if err := c.callJSON(ctx, methodPatch, projectPath(projectID, ""), body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProDeleteProject soft-deletes a project and revokes its API keys. Pro only.
func (c *Client) ProDeleteProject(ctx context.Context, projectID string) error {
	if err := c.requireTier(ctx, TargetPro, "ProDeleteProject"); err != nil {
		return err
	}
	return c.callJSON(ctx, methodDelete, projectPath(projectID, ""), nil, nil)
}

// -- API keys -----------------------------------------------------------------

// ListAPIKeys lists a project's API keys
// (GET /v1/projects/{projectID}/api-keys, paginated). Only key prefixes are
// returned, never full keys. Pro only.
func (c *Client) ListAPIKeys(ctx context.Context, projectID string, limit, offset int) (*ListApiKeysResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ListAPIKeys"); err != nil {
		return nil, err
	}
	var out ListApiKeysResponse
	path := projectPath(projectID, "/api-keys") + pageQuery(limit, offset)
	if err := c.getJSON(ctx, path, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// CreateAPIKey issues a new API key for a project
// (POST /v1/projects/{projectID}/api-keys). The plaintext key is returned in
// [CreateApiKeyResponse.Key] and is never retrievable again. Pro only.
func (c *Client) CreateAPIKey(
	ctx context.Context,
	projectID string,
	body CreateApiKeyRequest,
) (*CreateApiKeyResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "CreateAPIKey"); err != nil {
		return nil, err
	}
	var out CreateApiKeyResponse
	if err := c.callJSON(ctx, methodPost, projectPath(projectID, "/api-keys"), body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// RevokeAPIKey revokes an API key
// (DELETE /v1/projects/{projectID}/api-keys/{keyID}). The endpoint answers 204
// with no body. Pro only.
func (c *Client) RevokeAPIKey(ctx context.Context, projectID, keyID string) error {
	if err := c.requireTier(ctx, TargetPro, "RevokeAPIKey"); err != nil {
		return err
	}
	path := projectPath(projectID, "/api-keys/"+escapePathSegment(keyID))
	return c.callJSON(ctx, methodDelete, path, nil, nil)
}

// ProCreateRoleBoundAPIKey issues a read-only API key restricted to a custom
// project role, using a signed project-owner session
// (POST /v1/projects/{projectID}/api-keys/role-bound). body.Scope must be the
// explicit read scope. The plaintext key is returned once, in
// [CreateApiKeyResponse.Key]. [Client.BackendCreateRoleBoundAPIKey] is the
// Enterprise counterpart. Pro only.
func (c *Client) ProCreateRoleBoundAPIKey(
	ctx context.Context,
	projectID string,
	body CreateRoleBoundApiKeyRequest,
	sessionToken string,
) (*CreateApiKeyResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProCreateRoleBoundAPIKey"); err != nil {
		return nil, err
	}
	var out CreateApiKeyResponse
	path := projectPath(projectID, "/api-keys/role-bound")
	spec := requestSpec{method: methodPost, path: path, noConnectionRetry: true, retryRequiresOptIn: true}
	if err := c.callSessionJSON(ctx, sessionToken, spec, body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// -- integrations -------------------------------------------------------------

// ListIntegrations lists a project's integrations
// (GET /v1/projects/{projectID}/integrations, paginated). Pro only.
func (c *Client) ListIntegrations(
	ctx context.Context,
	projectID string,
	limit, offset int,
) (*ProIntegrationListResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ListIntegrations"); err != nil {
		return nil, err
	}
	var out ProIntegrationListResponse
	path := projectPath(projectID, "/integrations") + pageQuery(limit, offset)
	if err := c.getJSON(ctx, path, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// CreateIntegration registers an integration on a project
// (POST /v1/projects/{projectID}/integrations). Pro only.
func (c *Client) CreateIntegration(
	ctx context.Context,
	projectID string,
	body CreateIntegrationRequest,
) (*IntegrationResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "CreateIntegration"); err != nil {
		return nil, err
	}
	var out IntegrationResponse
	if err := c.callJSON(ctx, methodPost, projectPath(projectID, "/integrations"), body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// GetIntegration fetches one integration
// (GET /v1/projects/{projectID}/integrations/{integrationID}). Secrets are
// never included. Pro only.
func (c *Client) GetIntegration(ctx context.Context, projectID, integrationID string) (*IntegrationResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "GetIntegration"); err != nil {
		return nil, err
	}
	var out IntegrationResponse
	if err := c.getJSON(ctx, integrationPath(projectID, integrationID, ""), &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// GetIntegrationSync reads durable synchronization state. Pro only.
func (c *Client) GetIntegrationSync(ctx context.Context, projectID, integrationID string) (*IntegrationSyncResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "GetIntegrationSync"); err != nil {
		return nil, err
	}
	var out IntegrationSyncResponse
	if err := c.getJSON(ctx, integrationPath(projectID, integrationID, "/sync"), &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// SetIntegrationSync enables or disables durable synchronization. Pro only.
func (c *Client) SetIntegrationSync(
	ctx context.Context, projectID, integrationID string, body SetIntegrationSyncRequest,
) error {
	if err := c.requireTier(ctx, TargetPro, "SetIntegrationSync"); err != nil {
		return err
	}
	return c.callJSON(ctx, methodPut, integrationPath(projectID, integrationID, "/sync"), body, nil)
}

// BindIntegrationRagTarget permanently binds an integration to an existing
// collection in the same project (PUT /v1/projects/{project_id}/integrations/{iid}/sync/rag-target). Pro only.
func (c *Client) BindIntegrationRagTarget(
	ctx context.Context, projectID, integrationID string, body BindIntegrationRagTargetRequest,
) error {
	if err := c.requireTier(ctx, TargetPro, "BindIntegrationRagTarget"); err != nil {
		return err
	}
	return c.callJSON(ctx, methodPut, integrationPath(projectID, integrationID, "/sync/rag-target"), body, nil)
}

// DeleteIntegration removes an integration
// (DELETE /v1/projects/{projectID}/integrations/{integrationID}). The endpoint
// answers 204 with no body. Pro only.
func (c *Client) DeleteIntegration(ctx context.Context, projectID, integrationID string) error {
	if err := c.requireTier(ctx, TargetPro, "DeleteIntegration"); err != nil {
		return err
	}
	return c.callJSON(ctx, methodDelete, integrationPath(projectID, integrationID, ""), nil, nil)
}

// ConnectIntegration begins the OAuth connection flow for an integration
// (POST /v1/projects/{projectID}/integrations/{integrationID}/connect) and
// returns the provider authorization URL the end user must visit. Pro only.
func (c *Client) ConnectIntegration(ctx context.Context, projectID, integrationID string) (*BeginOAuthResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ConnectIntegration"); err != nil {
		return nil, err
	}
	var out BeginOAuthResponse
	path := integrationPath(projectID, integrationID, "/connect")
	if err := c.callJSON(ctx, methodPost, path, nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// DisconnectIntegration revokes an integration's stored OAuth credentials
// (POST /v1/projects/{projectID}/integrations/{integrationID}/disconnect). The
// endpoint answers 204 with no body. Pro only.
func (c *Client) DisconnectIntegration(ctx context.Context, projectID, integrationID string) error {
	if err := c.requireTier(ctx, TargetPro, "DisconnectIntegration"); err != nil {
		return err
	}
	path := integrationPath(projectID, integrationID, "/disconnect")
	return c.callJSON(ctx, methodPost, path, nil, nil)
}

// ListIntegrationDocuments lists the documents a connected integration exposes
// (GET /v1/projects/{projectID}/integrations/{integrationID}/documents). params
// may be nil to accept the source's defaults. Pro only.
func (c *Client) ListIntegrationDocuments(
	ctx context.Context,
	projectID, integrationID string,
	params *ListIntegrationDocumentsParams,
) (*ListDocumentsResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ListIntegrationDocuments"); err != nil {
		return nil, err
	}
	var out ListDocumentsResponse
	path := integrationPath(projectID, integrationID, "/documents") + encodeDocumentParams(params)
	if err := c.getJSON(ctx, path, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// FetchIntegrationDocument downloads one document's bytes from a connected
// integration
// (GET /v1/projects/{projectID}/integrations/{integrationID}/documents/{documentID}).
// The endpoint serves the source's own media type, so the body is returned
// undecoded, ready to hand to [Client.Extract] as a [FileSource]. Pro only.
func (c *Client) FetchIntegrationDocument(ctx context.Context, projectID, integrationID, documentID string) ([]byte, error) {
	if err := c.requireTier(ctx, TargetPro, "FetchIntegrationDocument"); err != nil {
		return nil, err
	}
	path := integrationPath(projectID, integrationID, "/documents/"+escapePathSegment(documentID))
	return c.getBytes(ctx, path)
}

// encodeDocumentParams renders the optional document-listing filters as a query
// suffix, or "" when nothing is set.
func encodeDocumentParams(params *ListIntegrationDocumentsParams) string {
	if params == nil {
		return ""
	}
	q := url.Values{}
	if params.MimeTypes != nil {
		q.Set("mime_types", *params.MimeTypes)
	}
	if params.FolderId != nil {
		q.Set("folder_id", *params.FolderId)
	}
	if params.Limit != nil {
		q.Set("limit", strconv.FormatInt(*params.Limit, 10))
	}
	if params.Offset != nil {
		q.Set("offset", strconv.FormatInt(*params.Offset, 10))
	}
	if encoded := q.Encode(); encoded != "" {
		return "?" + encoded
	}
	return ""
}

// -- RAG configuration --------------------------------------------------------

// GetRagConfig fetches a project's RAG config
// (GET /v1/projects/{projectID}/rag-config). Pro only.
func (c *Client) GetRagConfig(ctx context.Context, projectID string) (*RagConfigResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "GetRagConfig"); err != nil {
		return nil, err
	}
	var out RagConfigResponse
	if err := c.getJSON(ctx, projectPath(projectID, "/rag-config"), &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// SetRagConfig updates a project's RAG config
// (PUT /v1/projects/{projectID}/rag-config). Pro only.
func (c *Client) SetRagConfig(ctx context.Context, projectID string, body SetRagConfigRequest) (*RagConfigResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "SetRagConfig"); err != nil {
		return nil, err
	}
	var out RagConfigResponse
	if err := c.callJSON(ctx, methodPut, projectPath(projectID, "/rag-config"), body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProInviteUser creates a project invitation using a verified Pro OIDC session.
func (c *Client) ProInviteUser(ctx context.Context, projectID string, body CreateInvitationRequest, sessionToken string) (*CreateInvitationResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProInviteUser"); err != nil {
		return nil, err
	}
	var out CreateInvitationResponse
	spec := requestSpec{method: methodPost, path: projectPath(projectID, "/invitations"), noConnectionRetry: true}
	if err := c.callSessionJSON(ctx, sessionToken, spec, body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProRevokeInvitation revokes a pending invitation using a verified Pro OIDC session.
func (c *Client) ProRevokeInvitation(ctx context.Context, projectID, invitationID, sessionToken string) error {
	if err := c.requireTier(ctx, TargetPro, "ProRevokeInvitation"); err != nil {
		return err
	}
	path := projectPath(projectID, "/invitations/"+escapePathSegment(invitationID))
	spec := requestSpec{method: methodDelete, path: path, noConnectionRetry: true, retryRequiresOptIn: true}
	return c.callSessionJSON(ctx, sessionToken, spec, nil, nil)
}

// ProListMembers lists a project's members using a verified Pro OIDC session
// (GET /v1/projects/{projectID}/members, paginated).
func (c *Client) ProListMembers(ctx context.Context, projectID string, limit, offset int, sessionToken string) (*ListMembersResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProListMembers"); err != nil {
		return nil, err
	}
	var out ListMembersResponse
	spec := requestSpec{method: methodGet, path: projectPath(projectID, "/members") + pageQuery(limit, offset)}
	if err := c.callSessionJSON(ctx, sessionToken, spec, nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProRemoveMember removes an ordinary teammate's exact membership (not user)
// ID using a verified Pro owner session
// (DELETE /v1/projects/{projectID}/members/{membershipID}). A teammate who
// still owns a room yields a [ConflictError]; transfer the rooms first.
func (c *Client) ProRemoveMember(ctx context.Context, projectID, membershipID, sessionToken string) error {
	if err := c.requireTier(ctx, TargetPro, "ProRemoveMember"); err != nil {
		return err
	}
	path := projectPath(projectID, "/members/"+escapePathSegment(membershipID))
	spec := requestSpec{method: methodDelete, path: path, noConnectionRetry: true, retryRequiresOptIn: true}
	return c.callSessionJSON(ctx, sessionToken, spec, nil, nil)
}

// ProListProjectRoles lists a project's custom roles using a signed project-owner
// session (GET /v1/projects/{projectID}/roles, paginated).
// [Client.ListProjectRoles] is the Enterprise counterpart. Pro only.
func (c *Client) ProListProjectRoles(ctx context.Context, projectID string, limit, offset int, sessionToken string) (*ListProjectRolesResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProListProjectRoles"); err != nil {
		return nil, err
	}
	var out ListProjectRolesResponse
	spec := requestSpec{method: methodGet, path: projectPath(projectID, "/roles") + pageQuery(limit, offset)}
	if err := c.callSessionJSON(ctx, sessionToken, spec, nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProCreateProjectRole creates a custom role using a signed project-owner session
// (POST /v1/projects/{projectID}/roles). Pro accepts only the data_room.read
// permission. A name already in use yields a [ConflictError].
// [Client.CreateProjectRole] is the Enterprise counterpart. Pro only.
func (c *Client) ProCreateProjectRole(
	ctx context.Context,
	projectID string,
	body CreateProjectRoleRequest,
	sessionToken string,
) (*ProjectRoleResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProCreateProjectRole"); err != nil {
		return nil, err
	}
	var out ProjectRoleResponse
	spec := requestSpec{method: methodPost, path: projectPath(projectID, "/roles"), noConnectionRetry: true, retryRequiresOptIn: true}
	if err := c.callSessionJSON(ctx, sessionToken, spec, body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProListInvitations lists a project's pending invitations, without their
// tokens, using a verified Pro OIDC session
// (GET /v1/projects/{projectID}/invitations, paginated).
func (c *Client) ProListInvitations(ctx context.Context, projectID string, limit, offset int, sessionToken string) (*ListInvitationsResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProListInvitations"); err != nil {
		return nil, err
	}
	var out ListInvitationsResponse
	spec := requestSpec{method: methodGet, path: projectPath(projectID, "/invitations") + pageQuery(limit, offset)}
	if err := c.callSessionJSON(ctx, sessionToken, spec, nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProGetInvitationCapabilities reports whether the signed-in account can
// invite project teammates (GET /v1/projects/{projectID}/invitations/capabilities).
func (c *Client) ProGetInvitationCapabilities(
	ctx context.Context,
	projectID, sessionToken string,
) (*ProjectInvitationCapabilitiesResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProGetInvitationCapabilities"); err != nil {
		return nil, err
	}
	var out ProjectInvitationCapabilitiesResponse
	spec := requestSpec{method: methodGet, path: projectPath(projectID, "/invitations/capabilities")}
	if err := c.callSessionJSON(ctx, sessionToken, spec, nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

// ProAcceptInvitation consumes a project invitation as the verified invitee.
// Without [WithProProject], the invitation token determines the project.
func (c *Client) ProAcceptInvitation(ctx context.Context, body AcceptInvitationRequest, sessionToken string) (*MemberResponse, error) {
	if err := c.requireTier(ctx, TargetPro, "ProAcceptInvitation"); err != nil {
		return nil, err
	}
	var out MemberResponse
	spec := requestSpec{method: methodPost, path: "/v1/invitations/accept", noConnectionRetry: true}
	if err := c.callSessionJSON(ctx, sessionToken, spec, body, &out); err != nil {
		return nil, err
	}
	return &out, nil
}
