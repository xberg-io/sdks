package xberg

import (
	"context"
	"fmt"
	"net/url"
	"strings"
)

const (
	extractPath           = "/v1/extract"
	extractKeyedPath      = "/v1/extract/keyed"
	extractRegisteredPath = "/v1/extract/registered"
)

type proProjectKey struct{}

// WithProProject selects a Pro project for extraction/job operations,
// usage/audit, upload preparation and shared RAG collection/document,
// embedding-preset, retrieval, migration, job-status, saved-preset, auto-tune,
// tuning-profile, room-membership, room sharing, signed-original, publication,
// project-member and project-invitation operations. It also selects one for
// [Client.ListProRooms], [Client.ListDocumentVersions],
// [Client.RemoveRoomItemAtRevision] and [Client.RestoreObservedRoom]. Preset suggestions
// also accept this selector on Enterprise. Extraction and /v1/jobs selection require
// Pro. Enterprise ignores selection on other shared routes. Context deadlines and
// cancellation are preserved. ~keep
func WithProProject(ctx context.Context, projectID string) context.Context {
	return context.WithValue(ctx, proProjectKey{}, projectID)
}

func isExtractionSubmission(path string) bool {
	switch path {
	case extractPath, extractKeyedPath, extractRegisteredPath:
		return true
	default:
		return false
	}
}

func ownsJobProjectScope(method, path string) bool {
	parts := strings.Split(strings.TrimPrefix(path, "/"), "/")
	if isExtractionSubmission(path) {
		return method == methodPost
	}
	if ownsCrawlOrEnrichProjectScope(method, parts) {
		return true
	}
	if len(parts) < 2 || parts[0] != "v1" || parts[1] != "jobs" {
		return false
	}
	if method == methodDelete {
		return len(parts) == 3 && parts[2] != ""
	}
	if method != methodGet {
		return false
	}
	return len(parts) == 2 || (len(parts) == 3 && parts[2] != "") ||
		(len(parts) == 4 && parts[2] != "" && (parts[3] == "result" || parts[3] == "pages")) ||
		(len(parts) == 5 && parts[2] != "" && parts[3] == "pages" && parts[4] != "")
}

func ownsCrawlOrEnrichProjectScope(method string, parts []string) bool {
	if len(parts) < 2 || parts[0] != "v1" {
		return false
	}
	if parts[1] == "enrich" {
		return (method == methodPost && len(parts) == 2) ||
			(method == methodGet && len(parts) == 3 && parts[2] != "" &&
				parts[2] != "redact" && parts[2] != "classification-capabilities" &&
				parts[2] != "captioning-capabilities")
	}
	return method == methodGet && len(parts) == 4 && parts[1] == "crawl-jobs" &&
		parts[2] != "" && parts[3] == "events"
}

func ownsAsyncRagHeaderProjectScope(method string, parts []string) bool {
	if len(parts) < 4 || parts[0] != "v1" || parts[1] != "rag" {
		return false
	}
	if ownsLexicalHeaderProjectScope(method, parts) {
		return true
	}
	if parts[2] == "jobs" {
		return method == methodGet && len(parts) == 4 && parts[3] != ""
	}
	if parts[2] != "collections" || parts[3] == "" {
		return false
	}
	if len(parts) == 5 {
		return method == methodPost && parts[4] == "migrate-embeddings"
	}
	if len(parts) == 6 {
		return method == methodGet && parts[4] == "migrate-embeddings" && parts[5] != ""
	}
	return len(parts) == 7 && method == methodPost && parts[4] == scopeDocuments && parts[5] != "" &&
		parts[6] == "reindex"
}

// ownsLexicalHeaderProjectScope takes the segments of a /v1/rag/ path with at least four of them.
func ownsLexicalHeaderProjectScope(method string, parts []string) bool {
	if parts[3] == "" {
		return false
	}
	switch parts[2] {
	case "lexical-jobs":
		return method == methodGet && len(parts) == 4
	case "lexical-collections":
		return method == methodPost && len(parts) == 5 && parts[4] == scopeDocuments
	}
	return false
}

func ownsRagHeaderProjectScope(method, path string) bool {
	if path == embeddingPresetsPath {
		return method == methodGet
	}
	parts := strings.Split(strings.TrimPrefix(path, "/"), "/")
	if ownsAsyncRagHeaderProjectScope(method, parts) {
		return true
	}
	if len(parts) < 3 || parts[0] != "v1" || parts[1] != "rag" || parts[2] != "collections" {
		return false
	}
	if len(parts) == 3 {
		return method == methodGet || method == methodPost
	}
	if parts[3] == "" {
		return false
	}
	if len(parts) == 4 {
		return method == methodGet || method == methodDelete
	}
	return len(parts) == 5 && ownsRagCollectionResourceScope(method, parts[4])
}

func ownsRagCollectionResourceScope(method, resource string) bool {
	switch resource {
	case scopeDocuments:
		return method == methodGet || method == methodPost || method == methodDelete
	case "retrieve", "retrieve-ranked-full-text", "retrieve-ranked-full-text-documents":
		return method == methodPost
	case "ranked-full-text-availability", "ranked-full-text-documents-availability":
		return method == methodGet
	}
	return false
}

func ownsAccountOrUploadProjectHeader(method, path string) bool {
	switch path {
	case "/v1/usage", "/v1/audit":
		return method == methodGet
	case presignUploadPath, confirmUploadPath:
		return method == methodPost
	}
	return false
}

func ownsDocumentVersionsProjectHeader(method, path string) bool {
	parts := strings.Split(strings.TrimPrefix(path, "/"), "/")
	return method == methodGet && len(parts) == 4 && parts[0] == "v1" && parts[1] == scopeDocuments &&
		parts[2] != "" && parts[3] == "versions"
}

func ownsSavedPresetHeaderProjectScope(method, path string) bool {
	if path == savedPresetsPath {
		return method == methodGet || method == methodPost
	}
	parts := strings.Split(strings.TrimPrefix(path, "/"), "/")
	return len(parts) == 3 && parts[0] == "v1" && parts[1] == "saved_presets" && parts[2] != "" &&
		(method == methodGet || method == methodPatch || method == methodDelete)
}

func ownsTuningProfileHeaderProjectScope(method string, parts []string) bool {
	return (len(parts) == 2 && method == methodGet) ||
		(len(parts) == 3 && parts[2] != "" && (method == methodGet || method == methodDelete))
}

func ownsAutoTuneHeaderProjectScope(method, path string) bool {
	parts := strings.Split(strings.TrimPrefix(path, "/"), "/")
	if len(parts) < 2 || parts[0] != "v1" {
		return false
	}
	if parts[1] == "tuning-profiles" {
		return ownsTuningProfileHeaderProjectScope(method, parts)
	}
	if parts[1] != "auto-tune" {
		return false
	}
	if len(parts) == 2 {
		return method == methodGet || method == methodPost
	}
	if parts[2] == "" {
		return false
	}
	if len(parts) == 3 {
		if parts[2] == "capabilities" {
			return method == methodGet
		}
		return method == methodGet || method == methodDelete
	}
	return len(parts) == 4 && ((method == methodGet && parts[3] == "result") ||
		(method == methodPost && (parts[3] == "stop" || parts[3] == "promote")))
}

func ownsSuggestionProjectHeader(method, path string) bool {
	if path == presetSuggestionsPath {
		return method == methodGet || method == methodPost
	}
	parts := strings.Split(strings.TrimPrefix(path, "/"), "/")
	return method == methodGet && len(parts) == 4 && parts[0] == "v1" &&
		parts[1] == "preset-suggestions" && parts[2] == "saved-presets" && parts[3] != ""
}

// Route segments whose requests carry the Pro project selector.
const (
	scopeDocuments            = "documents"
	scopeMembers              = "members"
	scopeInvitations          = "invitations"
	scopeLinks                = "links"
	scopePublication          = "publication"
	scopeSignedOriginalPolicy = "signed-original-policy"
)

func ownsInvitationProjectHeader(method, path string) bool {
	if path == "/v1/invitations/accept" {
		return method == methodPost
	}
	parts := strings.Split(strings.TrimPrefix(path, "/"), "/")
	if len(parts) < 4 || parts[0] != "v1" || parts[1] != "projects" || parts[2] == "" {
		return false
	}
	if parts[3] == scopeMembers {
		return len(parts) == 4 && method == methodGet
	}
	if parts[3] != scopeInvitations {
		return false
	}
	return (len(parts) == 4 && (method == methodPost || method == methodGet)) ||
		(len(parts) == 5 && parts[4] != "" && method == methodDelete) ||
		(len(parts) == 5 && parts[4] == "capabilities" && method == methodGet)
}

func ownsRoomProjectHeader(method, path string) bool {
	parts := strings.Split(strings.TrimPrefix(path, "/"), "/")
	if len(parts) < 4 || parts[0] != "v1" || parts[1] != "rooms" || parts[2] == "" {
		return false
	}
	switch len(parts) {
	case 4:
		return ownsRoomCollectionProjectHeader(method, parts[3])
	case 5:
		return ownsRoomEntryProjectHeader(method, parts[3], parts[4])
	case 6:
		return parts[3] == "items" && parts[4] != "" &&
			((method == methodGet && (parts[5] == "content" || parts[5] == "download")) ||
				(method == methodDelete && parts[5] == "revision-bound"))
	}
	return false
}

func ownsRoomCollectionProjectHeader(method, resource string) bool {
	switch method {
	case methodGet:
		switch resource {
		case "eligible-members", scopeMembers, scopePublication, scopeLinks, scopeInvitations, scopeSignedOriginalPolicy:
			return true
		}
	case methodPost:
		switch resource {
		case "leave", "ownership", "restore-observed", scopeMembers, scopeLinks, scopeInvitations:
			return true
		}
	case methodPut:
		return resource == scopePublication || resource == scopeLinks || resource == scopeSignedOriginalPolicy
	}
	return false
}

func ownsRoomEntryProjectHeader(method, resource, entry string) bool {
	switch resource {
	case scopeMembers:
		return entry != "" && (method == methodDelete || method == methodPatch)
	case scopeLinks, scopeInvitations:
		return entry != "" && method == methodDelete
	case scopePublication:
		return entry == "approval" && method == methodPost
	}
	return false
}

func (c *Client) applyProProject(ctx context.Context, spec requestSpec) (requestSpec, error) {
	projectID, selected := ctx.Value(proProjectKey{}).(string)
	if !selected || spec.skipProProject {
		return spec, nil
	}
	u, err := url.Parse(spec.path)
	if err != nil {
		return spec, fmt.Errorf("xberg: parsing job request path: %w", err)
	}
	if ownsSuggestionProjectHeader(spec.method, u.EscapedPath()) {
		return applyProjectHeader(spec, projectID)
	}
	if spec.proProject || ownsRoomProjectHeader(spec.method, u.EscapedPath()) ||
		ownsInvitationProjectHeader(spec.method, u.EscapedPath()) ||
		ownsAccountOrUploadProjectHeader(spec.method, u.EscapedPath()) ||
		ownsDocumentVersionsProjectHeader(spec.method, u.EscapedPath()) ||
		ownsRagHeaderProjectScope(spec.method, u.EscapedPath()) ||
		ownsSavedPresetHeaderProjectScope(spec.method, u.EscapedPath()) ||
		ownsAutoTuneHeaderProjectScope(spec.method, u.EscapedPath()) {
		return c.applyProHeaderProject(ctx, spec, projectID)
	}
	if !ownsJobProjectScope(spec.method, u.EscapedPath()) {
		return spec, nil
	}
	if err := c.validateJobProject(ctx, projectID); err != nil {
		return spec, err
	}
	if isExtractionSubmission(u.Path) {
		spec.projectID = projectID
	} else {
		query := u.Query()
		query.Set("project_id", projectID)
		u.RawQuery = query.Encode()
		spec.path = u.String()
	}
	return spec, nil
}

func (c *Client) validateJobProject(ctx context.Context, projectID string) error {
	if strings.TrimSpace(projectID) == "" {
		return fmt.Errorf("xberg: Pro project ID must not be blank")
	}
	return c.requireTier(ctx, TargetPro, "job project selection")
}

func (c *Client) applyProHeaderProject(ctx context.Context, spec requestSpec, projectID string) (requestSpec, error) {
	tier, err := c.resolveTier(ctx)
	if err != nil {
		return spec, err
	}
	if tier != string(TargetPro) {
		return spec, nil
	}
	return applyProjectHeader(spec, projectID)
}

func applyProjectHeader(spec requestSpec, projectID string) (requestSpec, error) {
	if strings.TrimSpace(projectID) == "" {
		return spec, fmt.Errorf("xberg: Pro project ID must not be blank")
	}
	spec.projectID = projectID
	return spec, nil
}
