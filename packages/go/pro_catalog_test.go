package xberg_test

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/google/uuid"

	xberg "github.com/xberg-io/sdks/packages/go"
)

const (
	catalogKey     = "catalog-api-key"
	catalogSession = "catalog-human-session"
	catalogToken   = "44444444-4444-4444-8444-444444444444"
	catalogRole    = `{"id":"` + testRoomID + `","name":"Reader","permissions":["data_room.read"]}`
	catalogVersion = `[{"job_id":"` + testRoomID + `","filename":"a.pdf","mime_type":"application/pdf",` +
		`"file_size_bytes":3,"billable_pages":1,"content_hash":null,"created_at":"2026-01-01T00:00:00Z","status":"completed"}]`
	catalogDeletedRoom = `{"id":"` + testRoomID + `","project_id":"` + testRoomID + `","name":"Board","version":8,` +
		`"created_by":"u","created_at":"2026-01-01T00:00:00Z","updated_at":"2026-01-01T00:00:00Z",` +
		`"deletion_token":"` + catalogToken + `","rights":{"permissions":[]}}`
)

// catalogCase is one Pro operation, called with scopeProjectID selected on the context.
type catalogCase struct {
	name, method, uri, body, response string
	status                            int
	session                           bool // sends the call's own session token instead of the API key
	headers                           map[string]string
	replayed                          bool // a 503 is retried without an opt-in
	call                              func(context.Context, *xberg.Client) error
}

func catalogRoleCases() []catalogCase {
	roles := "/v1/projects/team%2Fone/roles"
	readScope := xberg.ApiKeyScopeRead
	return []catalogCase{
		{name: "GetCaptioningCapabilities", method: "GET", uri: "/v1/enrich/captioning-capabilities",
			response: `{"providers":["ollama"]}`, session: true, replayed: true,
			headers: map[string]string{"X-Project-ID": extractJobB},
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.GetCaptioningCapabilities(ctx, catalogSession, extractJobB)
				return expect(err, func() bool { return len(got.Providers) == 1 && got.Providers[0] == "ollama" })
			}},
		{name: "ProListProjectRoles", method: "GET", uri: roles + "?limit=2&offset=4", session: true, replayed: true,
			response: `{"roles":[` + catalogRole + `],"total":5,"limit":2,"offset":4}`,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.ProListProjectRoles(ctx, "team/one", 2, 4, catalogSession)
				return expect(err, func() bool { return got.Total == 5 && len(got.Roles) == 1 && got.Roles[0].Name == "Reader" })
			}},
		{name: "ProCreateProjectRole", method: "POST", uri: roles, session: true, status: http.StatusCreated,
			body: `{"name":"Reader","permissions":["data_room.read"]}`, response: catalogRole,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.ProCreateProjectRole(ctx, "team/one", xberg.CreateProjectRoleRequest{
					Name: "Reader", Permissions: []xberg.ProjectPermission{"data_room.read"},
				}, catalogSession)
				return expect(err, func() bool { return got.Id.String() == testRoomID })
			}},
		{name: "ProCreateRoleBoundAPIKey", method: "POST", uri: "/v1/projects/team%2Fone/api-keys/role-bound",
			session: true, status: http.StatusCreated,
			body:     `{"name":"reader","role_id":"` + testRoomID + `","scope":"read"}`,
			response: `{"id":"` + testRoomID + `","key":"plaintext","name":"reader"}`,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.ProCreateRoleBoundAPIKey(ctx, "team/one", xberg.CreateRoleBoundApiKeyRequest{
					Name: "reader", RoleId: uuid.MustParse(testRoomID), Scope: &readScope,
				}, catalogSession)
				return expect(err, func() bool { return got.Key == "plaintext" })
			}},
	}
}

func catalogRagCases() []catalogCase {
	collection := "/v1/rag/collections/team%2Fdocs"
	scoped := map[string]string{"X-Project-ID": scopeProjectID}
	pinned := map[string]string{"X-Project-ID": scopeProjectID, "X-Collection-ID": lexicalCollection}
	topK := int32(3)
	return []catalogCase{
		{name: "ListDocumentVersions", method: "GET", uri: "/v1/documents/doc%2Fid/versions?limit=2&offset=1",
			response: catalogVersion, headers: scoped, replayed: true,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.ListDocumentVersions(ctx, "doc/id", 2, 1)
				return expect(err, func() bool { return len(got) == 1 && got[0].Filename == "a.pdf" })
			}},
		{name: "ListManagedEmbeddingPresets", method: "GET", uri: "/v1/rag/embedding-presets",
			response: `{"presets":[]}`, headers: scoped, replayed: true,
			call: func(ctx context.Context, c *xberg.Client) error {
				_, err := c.ListManagedEmbeddingPresets(ctx)
				return err
			}},
		{name: "RagRankedFullTextDocumentsAvailability", method: "GET",
			uri: collection + "/ranked-full-text-documents-availability", response: `{"available":true}`,
			headers: pinned, replayed: true,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.RagRankedFullTextDocumentsAvailability(ctx, "team/docs", lexicalCollection)
				return expect(err, func() bool { return got.Available })
			}},
		{name: "RagRetrieveRankedFullTextDocuments", method: "POST",
			uri:  collection + "/retrieve-ranked-full-text-documents",
			body: `{"query":"phrase","top_k":3}`, headers: pinned,
			response: `{"documents":[{"document_id":"` + testRoomID + `","score":0.5}],"mode":"full_text"}`,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.RagRetrieveRankedFullTextDocuments(ctx, "team/docs",
					xberg.RankedDocumentRequest{Query: "phrase", TopK: &topK}, lexicalCollection)
				return expect(err, func() bool { return len(got.Documents) == 1 && got.Documents[0].Score == 0.5 })
			}},
		{name: "RagRetrieveRankedFullTextDocuments without a collection", method: "POST",
			uri:  collection + "/retrieve-ranked-full-text-documents",
			body: `{"query":"phrase"}`, headers: scoped, response: `{"documents":[],"mode":"full_text"}`,
			call: func(ctx context.Context, c *xberg.Client) error {
				_, err := c.RagRetrieveRankedFullTextDocuments(ctx, "team/docs", xberg.RankedDocumentRequest{Query: "phrase"}, "")
				return err
			}},
	}
}

func catalogRoomCases() []catalogCase {
	scoped := map[string]string{"X-Project-ID": scopeProjectID}
	item := "/v1/rooms/room%2Fone/items/doc%2Fid"
	return []catalogCase{
		{name: "ListProRooms first cursor page", method: "GET", uri: "/v1/rooms?limit=2&state=deleted",
			response: `{"rooms":[` + catalogDeletedRoom + `],"total":3,"limit":2,"offset":0,"next_cursor":"next+page"}`,
			headers:  map[string]string{"X-Project-ID": scopeProjectID, "X-Rooms-Pagination": "cursor"}, replayed: true,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.ListProRooms(ctx, &xberg.ListProRoomsOptions{
					State: xberg.ListRoomsParamsStateDeleted, Limit: 2, CursorPagination: true,
				})
				return expect(err, func() bool {
					return got.NextCursor != nil && *got.NextCursor == "next+page" && got.Rooms[0].DeletionToken.String() == catalogToken
				})
			}},
		{name: "ListProRooms next cursor page", method: "GET", uri: "/v1/rooms?cursor=next%2Bpage",
			response: `{"rooms":[],"total":3,"limit":50,"offset":0,"next_cursor":null}`, headers: scoped, replayed: true,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.ListProRooms(ctx, &xberg.ListProRoomsOptions{Cursor: "next+page"})
				return expect(err, func() bool { return got.NextCursor == nil })
			}},
		{name: "ListProRooms defaults", method: "GET", uri: "/v1/rooms", headers: scoped, replayed: true,
			response: `{"rooms":[],"total":0,"limit":50,"offset":0}`,
			call: func(ctx context.Context, c *xberg.Client) error {
				_, err := c.ListProRooms(ctx, nil)
				return err
			}},
		{name: "RestoreObservedRoom", method: "POST", uri: "/v1/rooms/room%2Fone/restore-observed",
			body: `{"deletion_token":"` + catalogToken + `"}`, response: roomBody, headers: scoped,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.RestoreObservedRoom(ctx, "room/one",
					xberg.RestoreObservedRoomRequest{DeletionToken: uuid.MustParse(catalogToken)})
				return expect(err, func() bool { return got.Version == 8 })
			}},
		{name: "RemoveRoomItemAtRevision", method: "DELETE", uri: item + "/revision-bound", status: http.StatusNoContent,
			headers: map[string]string{"X-Project-ID": scopeProjectID, "If-Match": `"8"`},
			call: func(ctx context.Context, c *xberg.Client) error {
				return c.RemoveRoomItemAtRevision(ctx, "room/one", "doc/id", 8)
			}},
		{name: "DownloadRoomItem at a room version", method: "GET", uri: item + "/download", response: "original",
			headers:  map[string]string{"X-Project-ID": scopeProjectID, "If-Match": `"8"`, "Accept": "*/*"},
			replayed: true,
			call: func(ctx context.Context, c *xberg.Client) error {
				got, err := c.DownloadRoomItem(ctx, "room/one", "doc/id", xberg.IfRoomVersion(8))
				return expect(err, func() bool { return string(got) == "original" })
			}},
	}
}

func catalogCases() []catalogCase {
	return append(append(catalogRoleCases(), catalogRagCases()...), catalogRoomCases()...)
}

func expect(err error, ok func() bool) error {
	if err == nil && !ok() {
		return errors.New("unexpected decoded response")
	}
	return err
}

func (tc catalogCase) check(t *testing.T, r *http.Request) {
	t.Helper()
	body, err := io.ReadAll(r.Body)
	if err != nil {
		t.Errorf("reading request body: %v", err)
	}
	if r.Method != tc.method || r.URL.RequestURI() != tc.uri || string(body) != tc.body {
		t.Errorf("request = %s %s %s, want %s %s %s", r.Method, r.URL.RequestURI(), body, tc.method, tc.uri, tc.body)
	}
	bearer := catalogKey
	if tc.session {
		bearer = catalogSession
	}
	if got := r.Header.Get("Authorization"); got != "Bearer "+bearer {
		t.Errorf("Authorization = %q, want %q", got, "Bearer "+bearer)
	}
	for _, name := range []string{"X-Project-ID", "X-Collection-ID", "X-Rooms-Pagination", "If-Match"} {
		if got := r.Header.Get(name); got != tc.headers[name] {
			t.Errorf("%s = %q, want %q", name, got, tc.headers[name])
		}
	}
	if accept := tc.headers["Accept"]; accept != "" && r.Header.Get("Accept") != accept {
		t.Errorf("Accept = %q, want %q", r.Header.Get("Accept"), accept)
	}
}

func TestProCatalogOperationsSendTheSpecifiedRequest(t *testing.T) {
	t.Parallel()
	for _, tc := range catalogCases() {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			var calls atomic.Int32
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				calls.Add(1)
				tc.check(t, r)
				if tc.status != 0 {
					w.WriteHeader(tc.status)
				}
				_, _ = io.WriteString(w, tc.response)
			}))
			defer server.Close()
			client := mustClient(t, xberg.WithBaseURL(server.URL), xberg.WithTarget(xberg.TargetPro), xberg.WithAPIKey(catalogKey))
			if err := tc.call(xberg.WithProProject(context.Background(), scopeProjectID), client); err != nil {
				t.Fatal(err)
			}
			if got := calls.Load(); got != 1 {
				t.Errorf("requests = %d, want 1", got)
			}
		})
	}
}

func TestProCatalogOperationsReplayOnlyReads(t *testing.T) {
	t.Parallel()
	for _, tc := range catalogCases() {
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			want := int32(1)
			if tc.replayed {
				want = 2
			}
			opts := []xberg.Option{xberg.WithTarget(xberg.TargetPro), xberg.WithRetries(1)}
			ctx := xberg.WithProProject(context.Background(), scopeProjectID)

			var unavailable atomic.Int32
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
				unavailable.Add(1)
				w.WriteHeader(http.StatusServiceUnavailable)
			}))
			defer server.Close()
			if err := tc.call(ctx, mustClient(t, append(opts, xberg.WithBaseURL(server.URL))...)); err == nil {
				t.Error("503 was reported as success")
			}
			if got := unavailable.Load(); got != want {
				t.Errorf("attempts after a 503 = %d, want %d", got, want)
			}

			var lost atomic.Int32
			if err := tc.call(ctx, mustClient(t, append(opts, xberg.WithBaseURL(hangUp(t, &lost)))...)); err == nil {
				t.Error("a lost response was reported as success")
			}
			if got := lost.Load(); got != want {
				t.Errorf("attempts after a lost response = %d, want %d", got, want)
			}
		})
	}
}

func TestProOneTimeWritesNeverReplayALostResponse(t *testing.T) {
	t.Parallel()
	for _, tc := range catalogRoleCases() {
		if tc.method != http.MethodPost {
			continue
		}
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			var calls atomic.Int32
			client := mustClient(t, xberg.WithBaseURL(hangUp(t, &calls)), xberg.WithTarget(xberg.TargetPro),
				xberg.WithRetries(2), xberg.WithRetryNonIdempotent(true))
			if err := tc.call(context.Background(), client); err == nil {
				t.Fatal("a lost response was reported as success")
			}
			if got := calls.Load(); got != 1 {
				t.Errorf("attempts = %d, want 1 even after the opt-in", got)
			}
		})
	}
}

func TestProCatalogOperationsRefuseEnterprise(t *testing.T) {
	t.Parallel()
	refused := 0
	for _, tc := range catalogCases() {
		if tc.name == "ListManagedEmbeddingPresets" {
			continue
		}
		refused++
		t.Run(tc.name, func(t *testing.T) {
			t.Parallel()
			client := mustClient(t, xberg.WithBaseURL(newRefusingServer(t)), xberg.WithTarget(xberg.TargetEnterprise))
			err := tc.call(context.Background(), client)
			var tier *xberg.TierError
			if !errors.As(err, &tier) || tier.Required != "pro" || tier.Actual != "enterprise" ||
				!strings.HasPrefix(tc.name, tier.Method) {
				t.Fatalf("error = %#v, want a TierError for %s", err, tc.name)
			}
		})
	}
	if refused != 14 {
		t.Fatalf("tier-gated cases = %d, want 14", refused)
	}
}

func TestProCatalogSessionsRejectABlankToken(t *testing.T) {
	t.Parallel()
	client := mustClient(t, xberg.WithBaseURL(newRefusingServer(t)), xberg.WithTarget(xberg.TargetPro), xberg.WithAPIKey(catalogKey))
	ctx := context.Background()
	_, captioning := client.GetCaptioningCapabilities(ctx, " ", "")
	_, list := client.ProListProjectRoles(ctx, testRoomID, 0, 0, "")
	_, create := client.ProCreateProjectRole(ctx, testRoomID, xberg.CreateProjectRoleRequest{}, "\t")
	_, key := client.ProCreateRoleBoundAPIKey(ctx, testRoomID, xberg.CreateRoleBoundApiKeyRequest{}, "")
	for name, err := range map[string]error{"captioning": captioning, "list roles": list, "create role": create, "create key": key} {
		if err == nil || !strings.Contains(err.Error(), "session token must not be blank") {
			t.Errorf("%s with a blank session = %v", name, err)
		}
	}
}

func TestRankedDocumentsAvailabilityRequiresAProject(t *testing.T) {
	t.Parallel()
	client := mustClient(t, xberg.WithBaseURL(newRefusingServer(t)), xberg.WithTarget(xberg.TargetPro))
	for name, ctx := range map[string]context.Context{
		"none":  context.Background(),
		"blank": xberg.WithProProject(context.Background(), " "),
	} {
		if _, err := client.RagRankedFullTextDocumentsAvailability(ctx, "docs", ""); err == nil {
			t.Errorf("%s project selection was accepted", name)
		}
	}
}

func TestRoomVersionConflictsStayTyped(t *testing.T) {
	t.Parallel()
	respond := func(status int, body string) *xberg.Client {
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
			w.WriteHeader(status)
			_, _ = io.WriteString(w, body)
		}))
		t.Cleanup(server.Close)
		return mustClient(t, xberg.WithBaseURL(server.URL), xberg.WithTarget(xberg.TargetPro))
	}
	ctx := context.Background()
	stale := respond(http.StatusPreconditionFailed, `{"error":{"code":"precondition_failed","message":"changed"}}`)
	_, download := stale.DownloadRoomItem(ctx, testRoomID, testRoomDocID, xberg.IfRoomVersion(7))
	for name, err := range map[string]error{
		"remove":   stale.RemoveRoomItemAtRevision(ctx, testRoomID, testRoomDocID, 7),
		"download": download,
	} {
		var failed *xberg.PreconditionFailedError
		if !errors.As(err, &failed) {
			t.Errorf("%s at a stale version = %v, want PreconditionFailedError", name, err)
		}
	}
	deleted := respond(http.StatusConflict, `{"error":{"code":"stale_room_deletion","message":"deleted again"}}`)
	_, err := deleted.RestoreObservedRoom(ctx, testRoomID, xberg.RestoreObservedRoomRequest{})
	var conflict *xberg.ConflictError
	if !errors.As(err, &conflict) || conflict.Code != "stale_room_deletion" {
		t.Errorf("stale restore = %v, want ConflictError", err)
	}
}
