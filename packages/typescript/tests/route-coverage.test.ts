import { expect, it, vi } from "vitest";
import {
  AuthError,
  PreconditionFailedError,
  ValidationError,
  XbergClient,
  XbergError,
  type PresetSuggestionRequest,
  type XbergClientOptions,
} from "../src/index.js";

const dataUrl = "https://data.example.test";
const backendUrl = "https://backend.example.test";
const publicationId = "a".repeat(64);

function transport(target: "pro" | "enterprise" | "auto" = "pro", options?: XbergClientOptions) {
  const fetch = vi.fn<typeof globalThis.fetch>();
  const client = new XbergClient({
    ...(target === "auto" ? {} : { target }),
    baseUrl: dataUrl,
    controlPlaneBaseUrl: backendUrl,
    controlPlaneToken: "original-session",
    headers: {
      Authorization: "Bearer default-data",
      Cookie: "example=private",
      "X-Api-Key": "private-key",
    },
    fetch,
    ...options,
  });
  return { client, fetch };
}

function expectRequest(
  fetch: ReturnType<typeof transport>["fetch"],
  method: string,
  url: string,
  body?: unknown,
): { headers: Headers; init: RequestInit } {
  expect(fetch).toHaveBeenCalledTimes(1);
  const [input, init] = fetch.mock.calls[0] ?? [];
  expect(String(input)).toBe(url);
  expect(init?.method).toBe(method);
  expect(init?.body).toBe(body === undefined ? undefined : JSON.stringify(body));
  fetch.mockClear();
  if (init === undefined) throw new Error("request options were not recorded");
  return { headers: new Headers(init.headers), init };
}

it("uses the Pro project selector for all preset suggestion routes", async () => {
  const { client, fetch } = transport();
  const project = { projectId: "other-project", sessionToken: "preset-session" };
  const draft = {
    model: "fixture-model",
    baseline: { kind: "builtin", id: "fixture", fingerprint: "fixture-fingerprint", version: "1" },
    samples: [{ job_id: "job-id", pages: [1], result_ordinal: 1 }],
  } satisfies PresetSuggestionRequest;
  const cases = [
    {
      run: () => client.listPresetSuggestionModels(project),
      method: "GET",
      path: "",
      response: { models: [] },
    },
    {
      run: () => client.getSavedPresetSuggestionBaseline("id /?", project),
      method: "GET",
      path: "/saved-presets/id%20%2F%3F",
      response: { revision: 3, fingerprint: "fixture" },
    },
    {
      run: () => client.suggestPreset(draft, project),
      method: "POST",
      path: "",
      body: draft,
      response: { revision: 1 },
    },
  ];
  for (const { run, method, path, body, response } of cases) {
    fetch.mockResolvedValueOnce(Response.json(response));
    expect(await run()).toEqual(response);
    const { headers } = expectRequest(fetch, method, dataUrl + "/v1/preset-suggestions" + path, body);
    expect(headers.get("x-project-id")).toBe("other-project");
    expect(headers.get("authorization")).toBe("Bearer preset-session");
  }
});

it("routes the Pro membership list and mutations through the selected project", async () => {
  const { client, fetch } = transport();
  const scope = { projectId: "other-project", sessionToken: "room-session" };
  const add = { user_id: "member", role: "viewer" } as const;
  const change = { role: "editor" } as const;
  const owner = { user_id: "member" };
  const room = dataUrl + "/v1/rooms/room%2Fid";
  const member = { user_id: "member", role: "editor" };
  const cases = [
    {
      run: () => client.listRoomMembers("room/id", { ...scope, limit: 3 }),
      method: "GET",
      path: "/members?limit=3",
      response: { members: [member] },
    },
    {
      run: () => client.listRoomEligibleMembers("room/id", { ...scope, limit: 3, offset: 2 }),
      method: "GET",
      path: "/eligible-members?limit=3&offset=2",
      response: { members: [] },
    },
    {
      run: () => client.addRoomMember("room/id", add, scope),
      method: "POST",
      path: "/members",
      body: add,
      response: member,
    },
    {
      run: () => client.removeRoomMember("room/id", "member/id", scope),
      method: "DELETE",
      path: "/members/member%2Fid",
    },
    {
      run: () => client.changeRoomMemberRole("room/id", "member/id", change, scope),
      method: "PATCH",
      path: "/members/member%2Fid",
      body: change,
      response: member,
    },
    { run: () => client.leaveRoom("room/id", scope), method: "POST", path: "/leave" },
    {
      run: () => client.transferRoomOwnership("room/id", owner, scope),
      method: "POST",
      path: "/ownership",
      body: owner,
    },
  ];
  for (const { run, method, path, body, response } of cases) {
    fetch.mockResolvedValueOnce(response === undefined ? new Response(null, { status: 204 }) : Response.json(response));
    expect(await run()).toEqual(response);
    const { headers } = expectRequest(fetch, method, room + path, body);
    expect(headers.get("x-project-id")).toBe("other-project");
    expect(headers.get("authorization")).toBe("Bearer room-session");
  }
});

it("routes Pro room sharing, previews and signed downloads through the selected project", async () => {
  const { client, fetch } = transport();
  const scope = { projectId: "other-project", sessionToken: "room-session" };
  const room = dataUrl + "/v1/rooms/room%2Fid";
  const link = { id: "link", role: "VIEWER", status: "active" };
  const invitation = { id: "invite", email: "fixture@example.test", role: "VIEWER" };
  const invite = { email: "fixture@example.test", role: "VIEWER" } as const;
  const policy = { enabled: true, room_version: 4 };
  const cases = [
    {
      run: () => client.getProRoomItemContent("room/id", "doc/id", scope),
      method: "GET",
      path: "/items/doc%2Fid/content",
      response: { document_id: "doc", filename: "a.pdf", mime_type: "application/pdf", status: "completed" },
    },
    {
      run: () => client.listRoomLinks("room/id", { ...scope, limit: 2 }),
      method: "GET",
      path: "/links?limit=2",
      response: { enabled: true, room_version: 3, links: [link], total: 1, limit: 2, offset: 0 },
    },
    {
      run: () => client.setRoomLinkAccess("room/id", { enabled: true }, 3, scope),
      method: "PUT",
      path: "/links",
      body: { enabled: true },
      ifMatch: '"3"',
      response: { enabled: true, room_version: 4 },
    },
    {
      run: () => client.createRoomLink("room/id", { role: "VIEWER" }, scope),
      method: "POST",
      path: "/links",
      body: { role: "VIEWER" },
      response: { ...link, token: "link-token" },
    },
    { run: () => client.revokeRoomLink("room/id", "link/id", scope), method: "DELETE", path: "/links/link%2Fid" },
    {
      run: () => client.listRoomInvitations("room/id", { ...scope, offset: 1 }),
      method: "GET",
      path: "/invitations?offset=1",
      response: { invitations: [invitation], total: 2, limit: 50, offset: 1 },
    },
    {
      run: () => client.createRoomInvitation("room/id", invite, scope),
      method: "POST",
      path: "/invitations",
      body: invite,
      response: { ...invitation, token: "invitation-token" },
    },
    {
      run: () => client.revokeRoomInvitation("room/id", "invite/id", scope),
      method: "DELETE",
      path: "/invitations/invite%2Fid",
    },
    {
      run: () => client.getRoomSignedOriginalPolicy("room/id", scope),
      method: "GET",
      path: "/signed-original-policy",
      response: { enabled: false, room_version: 3 },
    },
    {
      run: () => client.setRoomSignedOriginalPolicy("room/id", { enabled: true }, 3, scope),
      method: "PUT",
      path: "/signed-original-policy",
      body: { enabled: true },
      ifMatch: '"3"',
      response: policy,
    },
  ];
  for (const { run, method, path, body, response, ifMatch } of cases) {
    fetch.mockResolvedValueOnce(response === undefined ? new Response(null, { status: 204 }) : Response.json(response));
    expect(await run()).toEqual(response);
    const { headers } = expectRequest(fetch, method, room + path, body);
    expect(headers.get("x-project-id")).toBe("other-project");
    expect(headers.get("authorization")).toBe("Bearer room-session");
    expect(headers.get("if-match")).toBe(ifMatch ?? null);
  }
  fetch.mockResolvedValueOnce(new Response(new Uint8Array([37, 80, 68, 70])));
  expect(await client.downloadRoomItem("room/id", "doc/id", scope)).toEqual(new Uint8Array([37, 80, 68, 70]));
  const { headers } = expectRequest(fetch, "GET", room + "/items/doc%2Fid/download");
  expect(headers.get("x-project-id")).toBe("other-project");
  expect(headers.get("authorization")).toBe("Bearer room-session");
});

it("reads Pro project members, pending invitations and invitation capabilities with a human bearer", async () => {
  const { client, fetch } = transport();
  const scope = { sessionToken: "verified-human" };
  const cases = [
    {
      run: () => client.proListMembers("project/id", { ...scope, limit: 2 }),
      path: "/v1/projects/project%2Fid/members?limit=2",
      response: { members: [], total: 0, limit: 2, offset: 0 },
    },
    {
      run: () => client.proListInvitations("project/id", { ...scope, offset: 1 }),
      path: "/v1/projects/project%2Fid/invitations?offset=1",
      response: { invitations: [], total: 0, limit: 50, offset: 1 },
    },
    {
      run: () => client.proGetInvitationCapabilities("project/id", scope),
      path: "/v1/projects/project%2Fid/invitations/capabilities",
      response: { allow_owner_role: false },
    },
  ];
  for (const { run, path, response } of cases) {
    fetch.mockResolvedValueOnce(Response.json(response));
    expect(await run()).toEqual(response);
    const { headers } = expectRequest(fetch, "GET", dataUrl + path);
    expect(headers.get("authorization")).toBe("Bearer verified-human");
    expect(headers.has("x-project-id")).toBe(false);
  }
  await expect(client.proListMembers("project", { sessionToken: " " })).rejects.toBeInstanceOf(ValidationError);
  expect(fetch).not.toHaveBeenCalled();
});

it("removes a Pro teammate by membership ID once, and surfaces the room-owner conflict", async () => {
  const { client, fetch } = transport("pro", { retries: 2 });
  const scope = { sessionToken: "verified-owner" };
  const url = dataUrl + "/v1/projects/project%2Fid/members/membership%2Fid";
  fetch.mockResolvedValueOnce(new Response(null, { status: 204 }));
  expect(await client.proRemoveMember("project/id", "membership/id", scope)).toBeUndefined();
  const { headers } = expectRequest(fetch, "DELETE", url);
  expect(headers.get("authorization")).toBe("Bearer verified-owner");
  expect(headers.has("x-project-id")).toBe(false);

  const conflict = { error: { code: "member.owns_room", message: "The teammate owns a room" } };
  fetch.mockResolvedValueOnce(Response.json(conflict, { status: 409 }));
  const rejected = await client.proRemoveMember("project/id", "membership/id", scope).catch((error: unknown) => error);
  expect(rejected).toBeInstanceOf(XbergError);
  expect(rejected).toMatchObject({ status: 409, code: "member.owns_room", message: "The teammate owns a room" });
  expectRequest(fetch, "DELETE", url);

  await expect(client.proRemoveMember("project", "membership", { sessionToken: " " })).rejects.toBeInstanceOf(
    ValidationError,
  );
  expect(fetch).not.toHaveBeenCalled();
});

it("refuses Pro teammate removal on Enterprise before any request", async () => {
  const { client, fetch } = transport("enterprise");
  await expect(client.proRemoveMember("project", "membership", { sessionToken: "verified-owner" })).rejects.toThrow(
    /proRemoveMember\(\) is not available on the 'enterprise' tier/,
  );
  expect(fetch).not.toHaveBeenCalled();
});

it("sends Pro invitations with an explicit human bearer, and accepts without selecting a project", async () => {
  const { client, fetch } = transport();
  const scope = { sessionToken: "verified-human" };
  const invite = { email: "someone@example.test", role: "MEMBER" };
  const accept = { token: "invitation-fixture" };
  const cases = [
    {
      run: () => client.proInviteUser("project/id", invite, scope),
      method: "POST",
      path: "/v1/projects/project%2Fid/invitations",
      body: invite,
      response: { token: "issued", id: "invitation" },
    },
    {
      run: () => client.proRevokeInvitation("project/id", "invite/id", scope),
      method: "DELETE",
      path: "/v1/projects/project%2Fid/invitations/invite%2Fid",
    },
    {
      run: () => client.proAcceptInvitation(accept, scope),
      method: "POST",
      path: "/v1/invitations/accept",
      body: accept,
      response: { user_id: "member" },
    },
  ];
  for (const { run, method, path, body, response } of cases) {
    fetch.mockResolvedValueOnce(response === undefined ? new Response(null, { status: 204 }) : Response.json(response));
    expect(await run()).toEqual(response);
    const { headers } = expectRequest(fetch, method, dataUrl + path, body);
    expect(headers.get("authorization")).toBe("Bearer verified-human");
    expect(headers.has("x-project-id")).toBe(false);
  }
  await expect(client.proAcceptInvitation(accept, { sessionToken: " " })).rejects.toBeInstanceOf(ValidationError);
  expect(fetch).not.toHaveBeenCalled();
});

it("stages and approves the exact Pro room revision with If-Match, and reports a stale version", async () => {
  const { client, fetch } = transport();
  const scope = { projectId: "tenant", sessionToken: "room-session" };
  const current = {
    room_version: 12,
    generation: 4,
    published_revision: 10,
    approval_expires_at: null,
  };
  const published = { ...current, approval_expires_at: "2030-01-02T00:00:00Z" };
  const stage = { state: "published", mode: "reviewed" } as const;
  const approve = { generation: 4, published_revision: 10 };
  const url = dataUrl + "/v1/rooms/room/publication";
  fetch.mockResolvedValueOnce(Response.json(current));
  expect(await client.getProRoomPublication("room", scope)).toEqual(current);
  expect(expectRequest(fetch, "GET", url).headers.get("x-project-id")).toBe("tenant");
  fetch.mockResolvedValueOnce(Response.json(current));
  expect(await client.setProRoomPublication("room", stage, 11, scope)).toEqual(current);
  expect(expectRequest(fetch, "PUT", url, stage).headers.get("if-match")).toBe('"11"');
  fetch.mockResolvedValueOnce(Response.json(published));
  expect(await client.approveProRoomPublication("room", approve, 12, scope)).toEqual(published);
  expect(expectRequest(fetch, "POST", url + "/approval", approve).headers.get("if-match")).toBe('"12"');
  fetch.mockResolvedValueOnce(Response.json({ message: "room changed" }, { status: 412 }));
  await expect(client.approveProRoomPublication("room", approve, 12, scope)).rejects.toBeInstanceOf(
    PreconditionFailedError,
  );
  expectRequest(fetch, "POST", url + "/approval", approve);
});

it("preserves the Pro anonymous publication identity without sending credentials", async () => {
  const { client, fetch } = transport();
  for (const [run, path, payload] of [
    [() => client.getProPublicRoom("room/id"), "", { slug: "room" }],
    [() => client.listProPublicRoomItems("room/id", { limit: 2 }), "/items?limit=2", { items: [] }],
  ] as const) {
    fetch.mockResolvedValueOnce(Response.json(payload, { headers: { "X-Xberg-Room-Publication": publicationId } }));
    expect(await run()).toEqual({ publicationId, metadata: payload });
    const { headers, init } = expectRequest(fetch, "GET", dataUrl + "/public/rooms/room%2Fid" + path);
    for (const name of ["authorization", "cookie", "x-api-key"]) expect(headers.has(name)).toBe(false);
    expect(init.credentials).toBe("omit");
  }
  fetch.mockResolvedValueOnce(Response.json({ slug: "room" }));
  await expect(client.getProPublicRoom("room")).rejects.toBeInstanceOf(ValidationError);
  expectRequest(fetch, "GET", dataUrl + "/public/rooms/room");
});

it("uses the Enterprise control plane for explicit session rebinding without updating the configured token", async () => {
  const { client, fetch } = transport("enterprise");
  const body = { project_id: "project" };
  const rebound = { token: "replacement", expires_at: 1893542400 };
  fetch.mockResolvedValueOnce(Response.json(rebound));
  expect(await client.rebindSessionProject(body, "verified-human")).toEqual(rebound);
  const { headers, init } = expectRequest(fetch, "POST", backendUrl + "/auth/session/project", body);
  expect(headers.get("authorization")).toBe("Bearer verified-human");
  expect(headers.has("cookie")).toBe(false);
  expect(headers.has("x-api-key")).toBe(false);
  expect(init.credentials).toBe("omit");
  fetch.mockResolvedValueOnce(Response.json({}));
  await client.getUserProfile();
  expect(expectRequest(fetch, "GET", backendUrl + "/auth/profile").headers.get("authorization")).toBe(
    "Bearer original-session",
  );
  fetch.mockResolvedValueOnce(Response.json({ message: "invalid session" }, { status: 401 }));
  await expect(client.rebindSessionProject(body, "expired")).rejects.toBeInstanceOf(AuthError);
  expectRequest(fetch, "POST", backendUrl + "/auth/session/project", body);
  await expect(client.rebindSessionProject(body, "")).rejects.toBeInstanceOf(ValidationError);
  expect(fetch).not.toHaveBeenCalled();
});

it("reads page inventory in both editions and protects Pro-only routes on an Enterprise client", async () => {
  const pro = transport();
  const enterprise = transport("enterprise");
  const inventory = { pages: [1, 2] };
  pro.fetch.mockResolvedValueOnce(Response.json(inventory));
  expect(await pro.client.getJobPageInventory("job/id", { projectId: "tenant" })).toEqual(inventory);
  expectRequest(pro.fetch, "GET", dataUrl + "/v1/jobs/job%2Fid/pages?project_id=tenant");
  enterprise.fetch.mockResolvedValueOnce(Response.json(inventory));
  expect(await enterprise.client.getJobPageInventory("job/id", { projectId: "enterprise-tenant" })).toEqual(inventory);
  expectRequest(enterprise.fetch, "GET", dataUrl + "/v1/jobs/job%2Fid/pages?project_id=enterprise-tenant");
  for (const run of [
    () => enterprise.client.getProRoomPublication("room"),
    () => enterprise.client.getProPublicRoom("room"),
    () => enterprise.client.proAcceptInvitation({ token: "fixture" }, { sessionToken: "human" }),
  ])
    await expect(run()).rejects.toThrow("requires the 'pro' tier");
  expect(enterprise.fetch).not.toHaveBeenCalled();
});

it("reads Pro public metadata without first probing an unspecified target", async () => {
  const { client, fetch } = transport("auto");
  const metadata = { slug: "room" };
  fetch.mockResolvedValueOnce(Response.json(metadata, { headers: { "X-Xberg-Room-Publication": publicationId } }));
  expect(await client.getProPublicRoom("room")).toEqual({ publicationId, metadata });
  const { headers, init } = expectRequest(fetch, "GET", dataUrl + "/public/rooms/room");
  expect(headers.has("authorization")).toBe(false);
  expect(init.credentials).toBe("omit");
});

it("honors the invitation token's project without forwarding inherited credentials or scope", async () => {
  const { client, fetch } = transport("pro", {
    headers: {
      "X-Project-ID": "previous-project",
      "X-Api-Key": "old-key",
      Cookie: "previous=1",
      "Proxy-Authorization": "Basic fixture",
    },
  });
  const body = { token: "invitation" };
  const path = dataUrl + "/v1/invitations/accept";
  const member = { user_id: "member" };
  fetch.mockResolvedValueOnce(Response.json(member));
  expect(await client.proAcceptInvitation(body, { sessionToken: "human" })).toEqual(member);
  const { headers, init } = expectRequest(fetch, "POST", path, body);
  expect(headers.get("authorization")).toBe("Bearer human");
  for (const name of ["x-project-id", "x-api-key", "cookie", "proxy-authorization"]) {
    expect(headers.has(name)).toBe(false);
  }
  expect(init.credentials).toBe("omit");
  expect(init.redirect).toBe("manual");
  fetch.mockResolvedValueOnce(Response.json(member));
  await client.proAcceptInvitation(body, { sessionToken: "human", projectId: "invited-project" });
  expect(expectRequest(fetch, "POST", path, body).headers.get("x-project-id")).toBe("invited-project");
});

it("keeps Pro invitation paths authoritative and does not replay a failed revocation", async () => {
  const { client, fetch } = transport("pro", {
    baseUrl: dataUrl,
    headers: { "x-project-id": "33333333-3333-4333-8333-333333333333" },
    retries: 1,
    sleep: async () => {},
  });
  const selectedProject = "44444444-4444-4444-8444-444444444444";
  const signed = { sessionToken: "fixture-session" };
  const path = `${dataUrl}/v1/projects/${selectedProject}/invitations`;
  const invite = { email: "fixture@example.test", role: "MEMBER" as const };
  fetch.mockResolvedValueOnce(Response.json({ token: "fixture-invitation" }));
  await client.proInviteUser(selectedProject, invite, signed);
  expect(expectRequest(fetch, "POST", path, invite).headers.has("X-Project-ID")).toBe(false);

  fetch.mockResolvedValue(Response.json({ error: "gateway_timeout" }, { status: 504 }));
  await expect(client.proRevokeInvitation(selectedProject, "fixture", signed)).rejects.toThrow();
  expect(expectRequest(fetch, "DELETE", path + "/fixture").headers.has("X-Project-ID")).toBe(false);
  await expect(client.removeRoomMember("room", "member")).rejects.toThrow();
  expectRequest(fetch, "DELETE", dataUrl + "/v1/rooms/room/members/member");
});

it("isolates Pro publication traffic from inherited project headers and redirects", async () => {
  const { client, fetch } = transport("pro", {
    baseUrl: dataUrl,
    headers: {
      Authorization: "Bearer fixture-session",
      Cookie: "fixture=old",
      "x-project-id": "33333333-3333-4333-8333-333333333333",
    },
  });
  fetch.mockResolvedValueOnce(
    Response.json({ slug: "room" }, { headers: { "X-Xberg-Room-Publication": publicationId } }),
  );
  await client.getProPublicRoom("room");
  const anonymous = expectRequest(fetch, "GET", dataUrl + "/public/rooms/room");
  for (const name of ["authorization", "cookie", "x-project-id"]) {
    expect(anonymous.headers.has(name)).toBe(false);
  }
  expect(anonymous.init.redirect).toBe("manual");

  fetch.mockResolvedValueOnce(Response.json({ state: "private" }));
  await client.getProRoomPublication("room");
  const signed = expectRequest(fetch, "GET", dataUrl + "/v1/rooms/room/publication");
  expect(signed.headers.get("authorization")).toBe("Bearer fixture-session");
  expect(signed.headers.has("cookie")).toBe(false);
  expect(signed.init.redirect).toBe("manual");
});

it("does not replay invitation, publication or room grant writes after losing the response", async () => {
  const { client, fetch } = transport("pro", { retries: 1, sleep: async () => {} });
  const options = { sessionToken: "human" };
  const operations = [
    () => client.addRoomMember("room", { user_id: "member", role: "VIEWER" }),
    () => client.changeRoomMemberRole("room", "member", { role: "EDITOR" }),
    () => client.removeRoomMember("room", "member"),
    () => client.transferRoomOwnership("room", { user_id: "member" }),
    () => client.leaveRoom("room"),
    () => client.proInviteUser("project", { email: "person@example.test", role: "MEMBER" }, options),
    () => client.proRevokeInvitation("project", "invite", options),
    () => client.proAcceptInvitation({ token: "invite" }, options),
    () => client.setProRoomPublication("room", { state: "published" }, 7),
    () => client.approveProRoomPublication("room", { generation: 1, published_revision: 4 }, 8),
  ];
  for (const run of operations) {
    fetch.mockRejectedValue(new Error("response lost"));
    await expect(run()).rejects.toMatchObject({ status: 0 });
    expect(fetch).toHaveBeenCalledTimes(1);
    fetch.mockReset();
  }
  fetch.mockResolvedValueOnce(Response.json({}, { status: 429 }));
  fetch.mockResolvedValueOnce(Response.json({ user_id: "member" }));
  await expect(client.proAcceptInvitation({ token: "invite" }, options)).resolves.toEqual({ user_id: "member" });
  expect(fetch).toHaveBeenCalledTimes(2);
});
