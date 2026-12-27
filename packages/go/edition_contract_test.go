package xberg_test

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/cookiejar"
	"net/http/httptest"
	"net/url"
	"strings"
	"sync/atomic"
	"testing"
	"testing/synctest"

	"github.com/google/uuid"

	xberg "github.com/xberg-io/sdks/packages/go"
)

type editionRequest struct {
	method, uri, bearer, project, version, body string
}

func (want editionRequest) check(t *testing.T, r *http.Request) {
	t.Helper()
	body, err := io.ReadAll(r.Body)
	if err != nil {
		t.Errorf("read request body: %v", err)
	}
	got := editionRequest{r.Method, r.URL.RequestURI(), r.Header.Get("Authorization"),
		r.Header.Get("X-Project-ID"), r.Header.Get("If-Match"), string(body)}
	if got != want {
		t.Errorf("request = %#v, want %#v", got, want)
	}
}

type editionRoute struct {
	name, method, uri, body string
	run                     func(context.Context, *xberg.Client) error
}

func TestEditionRoutesSharedAcrossTargets(t *testing.T) {
	t.Parallel()
	room := "/v1/rooms/" + testRoomID
	const presetRequest = `{"baseline":{"fingerprint":"sha","id":"preset","kind":"built_in","version":"1"},"model":"configured","samples":[]}`
	tests := []editionRoute{
		{"suggestion models", "GET", "/v1/preset-suggestions", "", func(ctx context.Context, c *xberg.Client) error {
			_, err := c.ListPresetSuggestionModels(ctx)
			return err
		}},
		{"suggest preset", "POST", "/v1/preset-suggestions", presetRequest, func(ctx context.Context, c *xberg.Client) error {
			var request xberg.PresetSuggestionRequest
			if err := json.Unmarshal([]byte(presetRequest), &request); err != nil {
				return err
			}
			_, err := c.SuggestPreset(ctx, request)
			return err
		}},
		{"saved preset baseline", "GET", "/v1/preset-suggestions/saved-presets/preset%2Fname", "", func(ctx context.Context, c *xberg.Client) error {
			_, err := c.GetSavedPresetSuggestionBaseline(ctx, "preset/name")
			return err
		}},
		{"eligible members", "GET", room + "/eligible-members?limit=3&offset=2", "", func(ctx context.Context, c *xberg.Client) error {
			_, err := c.ListRoomEligibleMembers(ctx, testRoomID, 3, 2)
			return err
		}},
		{"job page inventory", "GET", "/v1/jobs/job%2Fid/pages", "", func(ctx context.Context, c *xberg.Client) error {
			_, err := c.GetJobPageInventory(ctx, "job/id")
			return err
		}},
		{"collection documents", "GET", "/v1/rag/collections/team%2Fname/documents?limit=3", "", func(ctx context.Context, c *xberg.Client) error {
			limit := int64(3)
			_, err := c.ListRagDocuments(ctx, "team/name", &xberg.ListRagDocumentsParams{Limit: &limit})
			return err
		}},
	}
	tests = append(tests, editionRoomGrantWrites(room)...)
	tests = append(tests, editionRoomSharingRoutes(room)...)
	for _, target := range []xberg.Target{xberg.TargetPro, xberg.TargetEnterprise} {
		t.Run(string(target), func(t *testing.T) {
			for _, tt := range tests {
				t.Run(tt.name, func(t *testing.T) {
					checkEditionRoute(t, target, tt)
				})
			}
		})
	}
}

func editionRoomGrantWrites(room string) []editionRoute {
	return []editionRoute{
		{"leave", "POST", room + "/leave", "", func(ctx context.Context, c *xberg.Client) error {
			return c.LeaveRoom(ctx, testRoomID)
		}},
		{"grant member", "POST", room + "/members", `{"role":"EDITOR","user_id":"user-7"}`, func(ctx context.Context, c *xberg.Client) error {
			_, err := c.AddRoomMember(ctx, testRoomID, xberg.AddMemberRequest{UserId: testRoomUser, Role: "EDITOR"})
			return err
		}},
		{"change role", "PATCH", room + "/members/user%2Fname", `{"role":"VIEWER"}`, func(ctx context.Context, c *xberg.Client) error {
			_, err := c.ChangeRoomMemberRole(ctx, testRoomID, "user/name", xberg.RoomChangeRoleRequest{Role: "VIEWER"})
			return err
		}},
		{"revoke member", "DELETE", room + "/members/user%2Fname", "", func(ctx context.Context, c *xberg.Client) error {
			return c.RemoveRoomMember(ctx, testRoomID, "user/name")
		}},
		{"transfer ownership", "POST", room + "/ownership", `{"user_id":"user-7"}`, func(ctx context.Context, c *xberg.Client) error {
			return c.TransferRoomOwnership(ctx, testRoomID, xberg.RoomTransferOwnershipRequest{UserId: testRoomUser})
		}},
	}
}

func editionRoomSharingRoutes(room string) []editionRoute {
	return []editionRoute{
		{"download item", "GET", room + "/items/doc%2Fid/download", "", func(ctx context.Context, c *xberg.Client) error {
			_, err := c.DownloadRoomItem(ctx, testRoomID, "doc/id")
			return err
		}},
		{"list links", "GET", room + "/links?limit=2", "", func(ctx context.Context, c *xberg.Client) error {
			_, err := c.ListRoomLinks(ctx, testRoomID, 2, 0)
			return err
		}},
		{"create link", "POST", room + "/links", `{"role":"VIEWER"}`, func(ctx context.Context, c *xberg.Client) error {
			_, err := c.CreateRoomLink(ctx, testRoomID, xberg.CreateRoomLinkRequest{Role: "VIEWER"})
			return err
		}},
		{"revoke link", "DELETE", room + "/links/link%2Fid", "", func(ctx context.Context, c *xberg.Client) error {
			return c.RevokeRoomLink(ctx, testRoomID, "link/id")
		}},
		{"list invitations", "GET", room + "/invitations?offset=1", "", func(ctx context.Context, c *xberg.Client) error {
			_, err := c.ListRoomInvitations(ctx, testRoomID, 0, 1)
			return err
		}},
		{"create invitation", "POST", room + "/invitations", `{"email":"fixture@example.invalid","role":"VIEWER"}`,
			func(ctx context.Context, c *xberg.Client) error {
				_, err := c.CreateRoomInvitation(ctx, testRoomID, xberg.RoomInviteRequest{Email: "fixture@example.invalid", Role: "VIEWER"})
				return err
			}},
		{"revoke invitation", "DELETE", room + "/invitations/invite%2Fid", "", func(ctx context.Context, c *xberg.Client) error {
			return c.RevokeRoomInvitation(ctx, testRoomID, "invite/id")
		}},
	}
}

func checkEditionRoute(t *testing.T, target xberg.Target, route editionRoute) {
	t.Helper()
	const key = "test-edition-bearer"
	const project = "0b6f8c1e-0000-4000-8000-000000000022"
	want := editionRequest{method: route.method, uri: route.uri, bearer: "Bearer " + key, body: route.body}
	ctx := context.Background()
	if target == xberg.TargetPro {
		ctx = xberg.WithProProject(ctx, project)
		if route.name == "job page inventory" {
			want.uri += "?project_id=" + project
		} else {
			want.project = project
		}
	} else if route.name != "job page inventory" {
		ctx = xberg.WithProProject(ctx, project)
		if strings.HasPrefix(route.uri, "/v1/preset-suggestions") {
			want.project = project
		}
	}
	var calls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		want.check(t, r)
		if route.method == "DELETE" || strings.HasSuffix(r.URL.Path, "/leave") || strings.HasSuffix(r.URL.Path, "/ownership") {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		if route.name == "grant member" {
			w.WriteHeader(http.StatusCreated)
		}
		_, _ = io.WriteString(w, "{}")
	}))
	defer server.Close()
	c := mustClient(t, xberg.WithTarget(target), xberg.WithAPIKey(key), xberg.WithBaseURL(server.URL))
	if err := route.run(ctx, c); err != nil {
		t.Errorf("call: %v", err)
	}
	if calls.Load() != 1 {
		t.Errorf("request count = %d, want 1", calls.Load())
	}
}

func TestEditionProInvitationsUseProOriginAndProjectScope(t *testing.T) {
	t.Parallel()
	const invitation = "342a0e00-0000-4000-8000-000000000022"
	const auth = "Bearer human-session-fixture"
	path := "/v1/projects/" + testRoomID + "/invitations"
	var acceptCalls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case path:
			editionRequest{"POST", path, auth, testRoomID, "", `{"email":"candidate@example.invalid","role":"MEMBER"}`}.check(t, r)
			w.WriteHeader(http.StatusCreated)
			_, _ = io.WriteString(w, `{"id":"`+invitation+`","token":"invite-fixture"}`)
		case path + "/" + invitation:
			editionRequest{"DELETE", path + "/" + invitation, auth, testRoomID, "", ""}.check(t, r)
			w.WriteHeader(http.StatusNoContent)
		case "/v1/invitations/accept":
			var projectID string
			if acceptCalls.Add(1) == 2 {
				projectID = testRoomID
			}
			editionRequest{"POST", "/v1/invitations/accept", auth, projectID, "", `{"token":"invite-fixture"}`}.check(t, r)
			_, _ = io.WriteString(w, `{"id":"membership-id","role":"MEMBER"}`)
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL)
			w.WriteHeader(http.StatusBadRequest)
		}
	}))
	defer server.Close()
	c := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(server.URL),
		xberg.WithControlPlaneBaseURL(newRefusingServer(t)), xberg.WithAPIKey("store-data-plane-fixture"),
		xberg.WithControlPlaneToken("separate-control-plane-fixture"))
	ctx := xberg.WithProProject(context.Background(), testRoomID)
	invite, err := c.ProInviteUser(ctx, testRoomID, xberg.CreateInvitationRequest{Email: "candidate@example.invalid", Role: "MEMBER"}, "human-session-fixture")
	if err != nil || invite.Id != invitation || invite.Token != "invite-fixture" {
		t.Fatalf("invitation = %#v, %v", invite, err)
	}
	if err := c.ProRevokeInvitation(ctx, testRoomID, invitation, "human-session-fixture"); err != nil {
		t.Fatalf("revoke: %v", err)
	}
	for _, acceptContext := range []context.Context{context.Background(), ctx} {
		member, err := c.ProAcceptInvitation(acceptContext, xberg.AcceptInvitationRequest{Token: "invite-fixture"}, "human-session-fixture")
		if err != nil || member.Id != "membership-id" || member.Role != "MEMBER" {
			t.Fatalf("membership = %#v, %v", member, err)
		}
	}
	if acceptCalls.Load() != 2 {
		t.Errorf("invitation accept calls = %d, want 2", acceptCalls.Load())
	}
}

func TestEditionProRoomSignedOriginalsAndPreviewUseProjectScope(t *testing.T) {
	t.Parallel()
	const auth = "Bearer room-manager-fixture"
	room := "/v1/rooms/" + testRoomID
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.Method + " " + r.URL.Path {
		case "GET " + room + "/signed-original-policy":
			editionRequest{"GET", room + "/signed-original-policy", auth, testRoomID, "", ""}.check(t, r)
			_, _ = io.WriteString(w, `{"enabled":false,"room_version":7}`)
		case "PUT " + room + "/signed-original-policy":
			editionRequest{"PUT", room + "/signed-original-policy", auth, testRoomID, `"7"`, `{"enabled":true}`}.check(t, r)
			_, _ = io.WriteString(w, `{"enabled":true,"room_version":8}`)
		case "PUT " + room + "/links":
			editionRequest{"PUT", room + "/links", auth, testRoomID, `"8"`, `{"enabled":true}`}.check(t, r)
			_, _ = io.WriteString(w, `{"enabled":true,"room_version":9}`)
		case "GET " + room + "/items/doc%2Fid/content", "GET " + room + "/items/doc/id/content":
			editionRequest{"GET", room + "/items/doc%2Fid/content", auth, testRoomID, "", ""}.check(t, r)
			_, _ = io.WriteString(w, `{"document_id":"`+testRoomID+`","filename":"a.pdf","mime_type":"application/pdf","preview_pages":[],"status":"completed"}`)
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL)
			w.WriteHeader(http.StatusBadRequest)
		}
	}))
	defer server.Close()
	c := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(server.URL), xberg.WithAPIKey("room-manager-fixture"))
	ctx := xberg.WithProProject(context.Background(), testRoomID)
	policy, err := c.GetRoomSignedOriginalPolicy(ctx, testRoomID)
	if err != nil || policy.Enabled || policy.RoomVersion != 7 {
		t.Fatalf("get policy = %#v, %v", policy, err)
	}
	policy, err = c.SetRoomSignedOriginalPolicy(ctx, testRoomID, 7, xberg.SignedOriginalPolicyRequest{Enabled: true})
	if err != nil || !policy.Enabled || policy.RoomVersion != 8 {
		t.Fatalf("set policy = %#v, %v", policy, err)
	}
	access, err := c.SetRoomLinkAccess(ctx, testRoomID, 8, xberg.SetRoomLinkAccessRequest{Enabled: true})
	if err != nil || !access.Enabled || access.RoomVersion != 9 {
		t.Fatalf("link access = %#v, %v", access, err)
	}
	preview, err := c.GetProRoomItemContent(ctx, testRoomID, "doc/id")
	if err != nil || preview.Filename != "a.pdf" || preview.PreviewPages == nil || len(*preview.PreviewPages) != 0 {
		t.Fatalf("item preview = %#v, %v", preview, err)
	}
}

func TestEditionProProjectMembershipReadsUseHumanSession(t *testing.T) {
	t.Parallel()
	const auth = "Bearer human-session-fixture"
	project := "/v1/projects/" + testRoomID
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case project + "/members":
			editionRequest{"GET", project + "/members?limit=2", auth, "", "", ""}.check(t, r)
			_, _ = io.WriteString(w, `{"members":[],"total":0,"limit":2,"offset":0}`)
		case project + "/invitations":
			editionRequest{"GET", project + "/invitations?offset=1", auth, "", "", ""}.check(t, r)
			_, _ = io.WriteString(w, `{"invitations":[],"total":3,"limit":50,"offset":1}`)
		case project + "/invitations/capabilities":
			editionRequest{"GET", project + "/invitations/capabilities", auth, "", "", ""}.check(t, r)
			_, _ = io.WriteString(w, `{"allow_owner_role":true}`)
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL)
			w.WriteHeader(http.StatusBadRequest)
		}
	}))
	defer server.Close()
	c := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(server.URL), xberg.WithAPIKey("store-data-plane-fixture"))
	ctx := context.Background()
	members, err := c.ProListMembers(ctx, testRoomID, 2, 0, "human-session-fixture")
	if err != nil || members.Limit != 2 {
		t.Fatalf("members = %#v, %v", members, err)
	}
	invitations, err := c.ProListInvitations(ctx, testRoomID, 0, 1, "human-session-fixture")
	if err != nil || invitations.Total != 3 {
		t.Fatalf("invitations = %#v, %v", invitations, err)
	}
	capabilities, err := c.ProGetInvitationCapabilities(ctx, testRoomID, "human-session-fixture")
	if err != nil || !capabilities.AllowOwnerRole {
		t.Fatalf("capabilities = %#v, %v", capabilities, err)
	}
	if _, err := c.ProListMembers(ctx, testRoomID, 0, 0, " "); err == nil {
		t.Fatal("blank session token was accepted")
	}
	enterprise := mustClient(t, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithBaseURL(newRefusingServer(t)))
	var tier *xberg.TierError
	if _, err := enterprise.GetRoomSignedOriginalPolicy(ctx, testRoomID); !errors.As(err, &tier) || tier.Required != "pro" {
		t.Fatalf("Enterprise signed-original policy = %v, want TierError requiring pro", err)
	}
}

func TestEditionProRemoveMemberSendsOneDeleteAndSurfacesRoomOwnerConflict(t *testing.T) {
	t.Parallel()
	const auth = "Bearer owner-session-fixture"
	path := "/v1/projects/" + testRoomID + "/members/membership%2Fid"
	var calls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		editionRequest{"DELETE", path, auth, "", "", ""}.check(t, r)
		if calls.Add(1) == 1 {
			w.WriteHeader(http.StatusNoContent)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusConflict)
		_, _ = io.WriteString(w, `{"error":{"code":"member.owns_room","message":"The teammate owns a room"}}`)
	}))
	defer server.Close()
	c := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(server.URL),
		xberg.WithAPIKey("store-data-plane-fixture"), xberg.WithRetries(2))
	ctx := xberg.WithProProject(context.Background(), "ambient-project")
	if err := c.ProRemoveMember(ctx, testRoomID, "membership/id", "owner-session-fixture"); err != nil {
		t.Fatalf("remove member: %v", err)
	}
	err := c.ProRemoveMember(ctx, testRoomID, "membership/id", "owner-session-fixture")
	var conflict *xberg.ConflictError
	if !errors.As(err, &conflict) || conflict.Status != http.StatusConflict || conflict.Code != "member.owns_room" ||
		conflict.Message != "The teammate owns a room" {
		t.Fatalf("room owner removal = %v, want ConflictError 409 member.owns_room", err)
	}
	if got := calls.Load(); got != 2 {
		t.Fatalf("DELETE calls = %d, want 2 (one per removal, no 409 retry)", got)
	}
	if err := c.ProRemoveMember(ctx, testRoomID, "membership/id", " "); err == nil {
		t.Fatal("blank session token was accepted")
	}
	enterprise := mustClient(t, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithBaseURL(newRefusingServer(t)))
	var tier *xberg.TierError
	if err := enterprise.ProRemoveMember(ctx, testRoomID, "membership/id", "owner-session-fixture"); !errors.As(err, &tier) ||
		tier.Required != "pro" {
		t.Fatalf("Enterprise ProRemoveMember = %v, want TierError requiring pro", err)
	}
}

func TestEditionProPublicationPreservesReviewVersionAndErrors(t *testing.T) {
	t.Parallel()
	const auth = "Bearer publisher-fixture"
	path := "/v1/rooms/" + testRoomID + "/publication"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.Method {
		case "GET":
			editionRequest{"GET", path, auth, testRoomID, "", ""}.check(t, r)
		case "PUT":
			editionRequest{"PUT", path, auth, testRoomID, `"7"`, `{"state":"published"}`}.check(t, r)
		case "POST":
			version := r.Header.Get("If-Match")
			editionRequest{"POST", path + "/approval", auth, testRoomID, version, `{"generation":3,"published_revision":2}`}.check(t, r)
			if version == `"7"` {
				w.WriteHeader(http.StatusPreconditionFailed)
				_, _ = io.WriteString(w, `{"error":{"code":"precondition_failed","message":"room version changed"}}`)
				return
			}
			if version != `"8"` {
				t.Errorf("approval If-Match = %q, want quoted room version 8", version)
			}
		default:
			t.Errorf("unexpected request %s %s", r.Method, r.URL)
			w.WriteHeader(http.StatusBadRequest)
			return
		}
		_, _ = io.WriteString(w, `{"room_version":8,"generation":3,"published_revision":2,"approval_expires_at":"2026-12-10T01:00:00Z"}`)
	}))
	defer server.Close()
	c := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(server.URL), xberg.WithAPIKey("publisher-fixture"))
	ctx := xberg.WithProProject(context.Background(), testRoomID)
	got, err := c.GetProRoomPublication(ctx, testRoomID)
	if err != nil || got.RoomVersion != 8 {
		t.Fatalf("get publication = %#v, %v", got, err)
	}
	got, err = c.SetProRoomPublication(ctx, testRoomID, 7, xberg.SetPublicationRequest{State: "published"})
	if err != nil || got.RoomVersion != 8 {
		t.Fatalf("set publication = %#v, %v", got, err)
	}
	request := xberg.ApprovePublicationRequest{Generation: 3, PublishedRevision: 2}
	_, err = c.ApproveProRoomPublication(ctx, testRoomID, 7, request)
	var stale *xberg.PreconditionFailedError
	if !errors.As(err, &stale) {
		t.Fatalf("stale approval = %v, want PreconditionFailedError", err)
	}
	got, err = c.ApproveProRoomPublication(ctx, testRoomID, 8, request)
	if err != nil || got.ApprovalExpiresAt == nil || got.ApprovalExpiresAt.Unix() != 1796864400 {
		t.Fatalf("approve publication = %#v, %v", got, err)
	}
}

func TestEditionProPublicReadsPreservePublicationIdentityWithoutCredentials(t *testing.T) {
	t.Parallel()
	const path = "/public/rooms/published%2Froom"
	firstID := strings.Repeat("a", 64)
	nextID := strings.Repeat("b", 64)
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Cookie") != "" {
			t.Error("anonymous route received cookie")
		}
		switch r.URL.RequestURI() {
		case path:
			editionRequest{"GET", path, "", "", "", ""}.check(t, r)
			w.Header().Set("X-Xberg-Room-Publication", firstID)
			_, _ = io.WriteString(w, `{"name":"Read room"}`)
		case "/healthz":
			t.Error("anonymous first read unexpectedly probed tier")
			w.WriteHeader(http.StatusBadRequest)
		case "/public/rooms/redirected":
			http.Redirect(w, r, path, http.StatusTemporaryRedirect)
		case "/public/rooms/unidentified":
			_, _ = io.WriteString(w, `{"name":"unidentified"}`)
		case "/public/rooms/malformed":
			w.Header().Set("X-Xberg-Room-Publication", strings.Repeat("A", 64))
			_, _ = io.WriteString(w, `{"name":"malformed"}`)
		case "/public/rooms/duplicated":
			w.Header().Add("X-Xberg-Room-Publication", firstID)
			w.Header().Add("X-Xberg-Room-Publication", nextID)
			_, _ = io.WriteString(w, `{"name":"duplicated"}`)
		case path + "/items?limit=2&offset=2":
			editionRequest{"GET", path + "/items?limit=2&offset=2", "", "", "", ""}.check(t, r)
			w.Header().Set("X-Xberg-Room-Publication", nextID)
			_, _ = io.WriteString(w, `{"items":[],"limit":2,"offset":2,"total":2}`)
		default:
			w.WriteHeader(http.StatusNotFound)
			_, _ = io.WriteString(w, `{"error":{"code":"not_found","message":"publication unavailable"}}`)
		}
	}))
	defer server.Close()
	cookies, err := cookiejar.New(nil)
	if err != nil {
		t.Fatal(err)
	}
	host, err := url.Parse(server.URL)
	if err != nil {
		t.Fatal(err)
	}
	cookies.SetCookies(host, []*http.Cookie{{Name: "session", Value: "private-session-fixture"}})
	client := server.Client()
	client.Jar = cookies
	c := mustClient(t, xberg.WithBaseURL(server.URL), xberg.WithHTTPClient(client), xberg.WithAPIKey("private-api-fixture"))
	ctx := xberg.WithProProject(context.Background(), testRoomID)
	got, err := c.GetProPublicRoom(ctx, "published/room")
	if err != nil || got.Name != "Read room" || got.PublicationID != firstID {
		t.Fatalf("room = %#v, %v", got, err)
	}
	items, err := c.ListProPublicRoomItems(ctx, "published/room", 2, 2)
	if err != nil || items.Offset != 2 || items.PublicationID != nextID {
		t.Fatalf("items = %#v, %v", items, err)
	}
	for _, slug := range []string{"unidentified", "malformed", "duplicated"} {
		if _, err := c.GetProPublicRoom(ctx, slug); err == nil || !strings.Contains(err.Error(), "publication identity") {
			t.Errorf("%s publication = %v, want invalid publication identity", slug, err)
		}
	}
	if _, err := c.GetProPublicRoom(ctx, "redirected"); err == nil {
		t.Error("redirected public read unexpectedly succeeded")
	}
	_, err = c.GetProPublicRoom(ctx, "hidden")
	var missing *xberg.NotFoundError
	if !errors.As(err, &missing) {
		t.Fatalf("hidden room = %v, want NotFoundError", err)
	}
}

func TestEditionRebindSessionUsesConfiguredBackendWithoutMutatingBearer(t *testing.T) {
	t.Parallel()
	backend := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/auth/session/project":
			editionRequest{"POST", "/auth/session/project", "Bearer original-session-fixture", "", "", `{"project_id":"` + testRoomID + `"}`}.check(t, r)
			_, _ = io.WriteString(w, `{"token":"replacement-session-fixture","expires_at":1796864400}`)
		case "/auth/profile":
			editionRequest{"GET", "/auth/profile", "Bearer configured-session-fixture", "", "", ""}.check(t, r)
			_, _ = io.WriteString(w, `{}`)
		default:
			t.Errorf("unexpected backend path %s", r.URL.Path)
			w.WriteHeader(http.StatusBadRequest)
		}
	}))
	defer backend.Close()
	c := mustClient(t, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithBaseURL(newRefusingServer(t)),
		xberg.WithAPIKey("data-plane-fixture"), xberg.WithControlPlaneBaseURL(backend.URL), xberg.WithControlPlaneToken("configured-session-fixture"))
	ctx := context.Background()
	request := xberg.RebindProjectRequest{ProjectId: uuid.MustParse(testRoomID)}
	got, err := c.RebindSessionProject(ctx, request, "original-session-fixture")
	if err != nil || got.Token != "replacement-session-fixture" || got.ExpiresAt != 1796864400 {
		t.Fatalf("rebind response = %#v, %v", got, err)
	}
	if _, err := c.GetUserProfile(ctx); err != nil {
		t.Fatalf("subsequent call: %v", err)
	}
	pro := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(newRefusingServer(t)))
	_, err = pro.RebindSessionProject(ctx, request, "original-session-fixture")
	var tier *xberg.TierError
	if !errors.As(err, &tier) || tier.Required != "enterprise" {
		t.Fatalf("wrong-tier call = %v, want Enterprise TierError", err)
	}
}

func TestEditionJobInventoryExplicitProjectWorksOnBothTargets(t *testing.T) {
	t.Parallel()
	for _, target := range []xberg.Target{xberg.TargetEnterprise, xberg.TargetPro} {
		t.Run(string(target), func(t *testing.T) {
			const key = "page-inventory-fixture"
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				editionRequest{"GET", "/v1/jobs/job-id/pages?project_id=" + testRoomID, "Bearer " + key, "", "", ""}.check(t, r)
				_, _ = io.WriteString(w, `{"pages":[1,3]}`)
			}))
			defer server.Close()
			c := mustClient(t, xberg.WithTarget(target), xberg.WithBaseURL(server.URL), xberg.WithAPIKey(key))
			ctx := xberg.WithProProject(context.Background(), "different-project-fixture")
			inventory, err := c.GetJobPageInventoryForProject(ctx, "job-id", testRoomID)
			if err != nil || len(inventory.Pages) != 2 || inventory.Pages[0] != 1 || inventory.Pages[1] != 3 {
				t.Fatalf("inventory = %#v, %v", inventory, err)
			}
		})
	}
}

func TestEditionExplicitHumanSessionRejectsBlankWithoutUsingConfiguredCredential(t *testing.T) {
	t.Parallel()
	origin := newRefusingServer(t)
	pro := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(origin), xberg.WithAPIKey("configured-fixture"))
	enterprise := mustClient(t, xberg.WithTarget(xberg.TargetEnterprise), xberg.WithBaseURL(origin),
		xberg.WithControlPlaneBaseURL(origin), xberg.WithControlPlaneToken("configured-fixture"))
	ctx := context.Background()
	_, inviteErr := pro.ProInviteUser(ctx, testRoomID, xberg.CreateInvitationRequest{}, "")
	revokeErr := pro.ProRevokeInvitation(ctx, testRoomID, testRoomID, " ")
	_, acceptErr := pro.ProAcceptInvitation(ctx, xberg.AcceptInvitationRequest{}, "")
	_, rebindErr := enterprise.RebindSessionProject(ctx, xberg.RebindProjectRequest{ProjectId: uuid.MustParse(testRoomID)}, " ")
	for operation, err := range map[string]error{"invite": inviteErr, "revoke": revokeErr, "accept": acceptErr, "rebind": rebindErr} {
		if err == nil || !strings.Contains(err.Error(), "session token must not be blank") {
			t.Errorf("%s = %v, want blank session token error", operation, err)
		}
	}
}

func TestEditionProSignedOperationsDoNotSendAmbientCookiesOrFollowRedirects(t *testing.T) {
	t.Parallel()
	for _, tc := range []struct {
		name, bearer string
		call         func(context.Context, *xberg.Client) error
	}{
		{"accept invitation", "invitee-fixture", acceptProInvitation},
		{"approve publication", "configured-publisher-fixture", approveProPublication},
	} {
		t.Run(tc.name, func(t *testing.T) {
			var attempts, redirected atomic.Int32
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.URL.Path == "/redirect-destination" {
					redirected.Add(1)
					_, _ = io.WriteString(w, `{}`)
					return
				}
				attempts.Add(1)
				if r.Header.Get("Authorization") != "Bearer "+tc.bearer || r.Header.Get("Cookie") != "" {
					t.Error("signed request must carry only the expected bearer credential")
				}
				http.Redirect(w, r, "/redirect-destination", http.StatusTemporaryRedirect)
			}))
			defer server.Close()
			origin, err := url.Parse(server.URL)
			if err != nil {
				t.Fatal(err)
			}
			jar, err := cookiejar.New(nil)
			if err != nil {
				t.Fatal(err)
			}
			jar.SetCookies(origin, []*http.Cookie{{Name: "ambient_session", Value: "test-cookie"}})
			httpClient := server.Client()
			httpClient.Jar = jar
			client := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL(server.URL),
				xberg.WithHTTPClient(httpClient), xberg.WithAPIKey("configured-publisher-fixture"))
			if err := tc.call(context.Background(), client); err == nil {
				t.Error("redirected signed operation unexpectedly succeeded")
			}
			if attempts.Load() != 1 || redirected.Load() != 0 {
				t.Fatalf("initial calls = %d, redirected calls = %d", attempts.Load(), redirected.Load())
			}
			if len(httpClient.Jar.Cookies(origin)) != 1 {
				t.Fatal("original client lost its ambient cookie")
			}
		})
	}
}

func acceptProInvitation(ctx context.Context, c *xberg.Client) error {
	_, err := c.ProAcceptInvitation(ctx, xberg.AcceptInvitationRequest{Token: "invite-fixture"}, "invitee-fixture")
	return err
}

func approveProPublication(ctx context.Context, c *xberg.Client) error {
	_, err := c.ApproveProRoomPublication(ctx, testRoomID, 7, xberg.ApprovePublicationRequest{Generation: 3, PublishedRevision: 2})
	return err
}

type editionTransport func(*http.Request) (*http.Response, error)

func (transport editionTransport) RoundTrip(req *http.Request) (*http.Response, error) {
	return transport(req)
}

func TestEditionProMutationsDoNotReplayAfterLosingTheResponse(t *testing.T) {
	t.Parallel()
	for _, tc := range []struct {
		name string
		call func(context.Context, *xberg.Client) error
	}{
		{"create invitation", func(ctx context.Context, c *xberg.Client) error {
			_, err := c.ProInviteUser(ctx, testRoomID, xberg.CreateInvitationRequest{}, "issuer-fixture")
			return err
		}},
		{"accept invitation", acceptProInvitation},
		{"revoke invitation", func(ctx context.Context, c *xberg.Client) error {
			return c.ProRevokeInvitation(ctx, testRoomID, testRoomID, "issuer-fixture")
		}},
		{"stage publication", func(ctx context.Context, c *xberg.Client) error {
			_, err := c.SetProRoomPublication(ctx, testRoomID, 7, xberg.SetPublicationRequest{State: "published"})
			return err
		}},
		{"approve publication", approveProPublication},
	} {
		t.Run(tc.name, func(t *testing.T) {
			checkEditionMutationDoesNotReplay(t, xberg.TargetPro, tc.call)
		})
	}
}

func TestEditionRoomGrantWritesDoNotReplayAfterLosingTheResponse(t *testing.T) {
	t.Parallel()
	for _, target := range []xberg.Target{xberg.TargetPro, xberg.TargetEnterprise} {
		for _, route := range editionRoomGrantWrites("/v1/rooms/" + testRoomID) {
			t.Run(string(target)+"/"+route.name, func(t *testing.T) {
				checkEditionMutationDoesNotReplay(t, target, route.run)
			})
		}
	}
}

func checkEditionMutationDoesNotReplay(t *testing.T, target xberg.Target, call func(context.Context, *xberg.Client) error) {
	t.Helper()
	attempts := 0
	transport := editionTransport(func(r *http.Request) (*http.Response, error) {
		attempts++
		if attempts == 1 {
			return nil, io.ErrUnexpectedEOF
		}
		return &http.Response{StatusCode: http.StatusOK, Header: make(http.Header), Body: io.NopCloser(strings.NewReader(`{}`)), Request: r}, nil
	})
	client := mustClient(t, xberg.WithTarget(target), xberg.WithBaseURL("http://fixture.test"),
		xberg.WithHTTPClient(&http.Client{Transport: transport}), xberg.WithRetries(1), xberg.WithRetryNonIdempotent(true))
	var connection *xberg.ConnectionError
	if err := call(context.Background(), client); !errors.As(err, &connection) || attempts != 1 {
		t.Fatalf("operation = %v, attempts = %d, want original connection error and one attempt", err, attempts)
	}
}

func TestEditionProInvitationCanRetryARejectedRateLimitedRequest(t *testing.T) {
	t.Parallel()
	attempts := 0
	transport := editionTransport(func(r *http.Request) (*http.Response, error) {
		attempts++
		status := http.StatusTooManyRequests
		if attempts > 1 {
			status = http.StatusOK
		}
		return &http.Response{StatusCode: status, Header: make(http.Header), Body: io.NopCloser(strings.NewReader(`{}`)), Request: r}, nil
	})
	client := mustClient(t, xberg.WithTarget(xberg.TargetPro), xberg.WithBaseURL("http://fixture.test"),
		xberg.WithHTTPClient(&http.Client{Transport: transport}), xberg.WithRetries(1))
	if err := acceptProInvitation(context.Background(), client); err != nil || attempts != 2 {
		t.Fatalf("accept invitation = %v, attempts = %d, want success on the second attempt", err, attempts)
	}
}

func TestProRevokeInvitationGatewayRetryRequiresOptIn(t *testing.T) {
	checkEditionGatewayRetry(t, xberg.TargetPro, func(ctx context.Context, client *xberg.Client) error {
		return client.ProRevokeInvitation(ctx, testRoomID, testRoomID, "issuer-fixture")
	})
}

func TestRoomGrantGatewayRetryRequiresOptIn(t *testing.T) {
	for _, target := range []xberg.Target{xberg.TargetPro, xberg.TargetEnterprise} {
		for _, route := range editionRoomGrantWrites("/v1/rooms/" + testRoomID) {
			t.Run(string(target)+"/"+route.name, func(t *testing.T) {
				checkEditionGatewayRetry(t, target, route.run)
			})
		}
	}
}

func checkEditionGatewayRetry(t *testing.T, target xberg.Target, call func(context.Context, *xberg.Client) error) {
	t.Helper()
	for _, status := range []int{http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout, http.StatusTooManyRequests} {
		for _, optIn := range []bool{false, true} {
			synctest.Test(t, func(t *testing.T) {
				calls := 0
				transport := editionTransport(func(r *http.Request) (*http.Response, error) {
					calls++
					if calls == 1 {
						return waitResponse(r, status, `{"error":"try later"}`), nil
					}
					return waitResponse(r, http.StatusNoContent, ""), nil
				})
				client := mustClient(t, xberg.WithTarget(target), xberg.WithBaseURL("https://fixture.test"),
					xberg.WithHTTPClient(&http.Client{Transport: transport}), xberg.WithRetries(1), xberg.WithRetryNonIdempotent(optIn))
				err := call(context.Background(), client)
				if optIn || status == http.StatusTooManyRequests {
					if calls != 2 || err != nil {
						t.Errorf("HTTP %d, opt-in %t: %d calls, err=%v; want two calls and success", status, optIn, calls, err)
					}
				} else {
					var base *xberg.XbergError
					if calls != 1 || !errors.As(err, &base) || base.Status != status {
						t.Errorf("HTTP %d, opt-in %t: %d calls, err=%v; want one call and original status", status, optIn, calls, err)
					}
				}
			})
		}
	}
}
