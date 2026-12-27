import { describe, expect, it, vi } from "vitest";
import {
  ConflictError,
  PreconditionFailedError,
  type Target,
  TierError,
  ValidationError,
  XbergClient,
  type XbergClientOptions,
} from "../src/index.js";

const PROJECT = "11111111-1111-4111-8111-111111111111";
const COLLECTION = "33333333-3333-4333-8333-333333333333";
const TOKEN = "44444444-4444-4444-8444-444444444444";
const SESSION = "owner-session";

function fixture(respond: () => Response | Promise<Response>, options: Partial<XbergClientOptions> = {}) {
  const requests: Request[] = [];
  const fetch = vi.fn<typeof globalThis.fetch>(async (input, init) => {
    requests.push(new Request(input, init));
    return respond();
  });
  const client = new XbergClient({
    baseUrl: "https://pro.test",
    target: "pro",
    apiKey: "project-key",
    headers: { "X-Project-ID": "default-project", Cookie: "private=1" },
    sleep: async () => {},
    fetch,
    ...options,
  });
  return { client, requests };
}

interface Operation {
  name: string;
  run: (client: XbergClient) => Promise<unknown>;
  method: string;
  url: string;
  /** Headers the request must carry; null means it must not. */
  headers: Record<string, string | null>;
  body?: object;
  response?: unknown;
  status?: number;
}

const signed = { authorization: `Bearer ${SESSION}`, cookie: null };
const keyed = { authorization: "Bearer project-key" };
const role = { name: "reader", permissions: ["data_room.read" as const] };
const roleKey = { name: "ci", role_id: COLLECTION, scope: "read" as const };
const search = { query: "phrase", top_k: 5 };
const restore = { deletion_token: TOKEN };
const scope = { projectId: PROJECT, sessionToken: SESSION };

const operations: Operation[] = [
  {
    name: "listDocumentVersions",
    run: (c) => c.listDocumentVersions("doc/1", { limit: 2, offset: 0, projectId: PROJECT }),
    method: "GET",
    url: "/v1/documents/doc%2F1/versions?limit=2&offset=0",
    headers: { ...keyed, "x-project-id": PROJECT },
    response: [{ job_id: TOKEN, version_sequence: 2 }],
  },
  {
    name: "getCaptioningCapabilities",
    run: (c) => c.getCaptioningCapabilities(SESSION, PROJECT),
    method: "GET",
    url: "/v1/enrich/captioning-capabilities",
    headers: { ...signed, "x-project-id": PROJECT },
    response: { providers: ["ollama"] },
  },
  {
    name: "getCaptioningCapabilities",
    run: (c) => c.getCaptioningCapabilities(SESSION),
    method: "GET",
    url: "/v1/enrich/captioning-capabilities",
    headers: { ...signed, "x-project-id": null },
    response: { providers: [] },
  },
  {
    name: "proListProjectRoles",
    run: (c) => c.proListProjectRoles("project/1", { sessionToken: SESSION, limit: 3, offset: 1 }),
    method: "GET",
    url: "/v1/projects/project%2F1/roles?limit=3&offset=1",
    headers: { ...signed, "x-project-id": null },
    response: { roles: [], total: 0, limit: 3, offset: 1 },
  },
  {
    name: "proCreateProjectRole",
    run: (c) => c.proCreateProjectRole("project/1", role, scope),
    method: "POST",
    url: "/v1/projects/project%2F1/roles",
    headers: { ...signed, "x-project-id": PROJECT },
    body: role,
    response: { id: COLLECTION, ...role },
    status: 201,
  },
  {
    name: "proCreateRoleBoundApiKey",
    run: (c) => c.proCreateRoleBoundApiKey("project/1", roleKey, { sessionToken: SESSION }),
    method: "POST",
    url: "/v1/projects/project%2F1/api-keys/role-bound",
    headers: { ...signed, "x-project-id": null },
    body: roleKey,
    response: { id: TOKEN, key: "plaintext" },
    status: 201,
  },
  {
    name: "ragRankedFullTextDocumentsAvailability",
    run: (c) => c.ragRankedFullTextDocumentsAvailability("group/a", { projectId: PROJECT, collectionId: COLLECTION }),
    method: "GET",
    url: "/v1/rag/collections/group%2Fa/ranked-full-text-documents-availability",
    headers: { ...keyed, "x-project-id": PROJECT, "x-collection-id": COLLECTION },
    response: { available: true },
  },
  {
    name: "ragRetrieveRankedFullTextDocuments",
    run: (c) =>
      c.ragRetrieveRankedFullTextDocuments("group/a", search, { projectId: PROJECT, collectionId: COLLECTION }),
    method: "POST",
    url: "/v1/rag/collections/group%2Fa/retrieve-ranked-full-text-documents",
    headers: { ...keyed, "x-project-id": PROJECT, "x-collection-id": COLLECTION },
    body: search,
    response: { mode: "full_text", documents: [] },
  },
  {
    name: "ragRetrieveRankedFullTextDocuments",
    run: (c) => c.ragRetrieveRankedFullTextDocuments("docs", search),
    method: "POST",
    url: "/v1/rag/collections/docs/retrieve-ranked-full-text-documents",
    headers: { ...keyed, "x-project-id": "default-project", "x-collection-id": null },
    body: search,
    response: { mode: "full_text", documents: [] },
  },
  {
    name: "removeRoomItemAtRevision",
    run: (c) => c.removeRoomItemAtRevision("room/1", "doc/1", 7, scope),
    method: "DELETE",
    url: "/v1/rooms/room%2F1/items/doc%2F1/revision-bound",
    headers: { ...signed, "x-project-id": PROJECT, "if-match": '"7"' },
    status: 204,
  },
  {
    name: "restoreObservedRoom",
    run: (c) => c.restoreObservedRoom("room/1", restore, scope),
    method: "POST",
    url: "/v1/rooms/room%2F1/restore-observed",
    headers: { ...signed, "x-project-id": PROJECT },
    body: restore,
    response: { id: "room/1", version: 8 },
  },
];

describe.each(operations)("$name ($method $url)", (operation) => {
  const answer = (): Response =>
    operation.response === undefined
      ? new Response(null, { status: 204 })
      : Response.json(operation.response, { status: operation.status ?? 200 });

  it("sends the documented request and returns the answer", async () => {
    const { client, requests } = fixture(answer);
    expect(await operation.run(client)).toEqual(operation.response);
    expect(requests).toHaveLength(1);
    const [request] = requests;
    expect([request?.method, request?.url]).toEqual([operation.method, `https://pro.test${operation.url}`]);
    for (const [name, value] of Object.entries(operation.headers)) {
      expect([name, request?.headers.get(name)]).toEqual([name, value]);
    }
    const text = (await request?.text()) ?? "";
    expect(text === "" ? undefined : JSON.parse(text)).toEqual(operation.body);
  });

  it("is refused on Enterprise before any request", async () => {
    const { client, requests } = fixture(answer, { target: "enterprise" });
    const error = await operation.run(client).catch((cause: unknown) => cause);
    expect(error).toBeInstanceOf(TierError);
    expect(error).toMatchObject({ method: operation.name, required: "pro", actual: "enterprise" });
    expect(requests).toEqual([]);
  });
});

it.each(operations.filter(({ method }) => method !== "GET"))(
  "does not replay $name after a 503 or a lost response",
  async (operation) => {
    const unavailable = fixture(() => Response.json({ error: "down" }, { status: 503 }), { retries: 2 });
    await expect(operation.run(unavailable.client)).rejects.toMatchObject({ status: 503 });
    expect(unavailable.requests).toHaveLength(1);

    const lost = fixture(() => Promise.reject(new Error("response lost")), { retries: 2 });
    await expect(operation.run(lost.client)).rejects.toMatchObject({ status: 0 });
    expect(lost.requests).toHaveLength(1);
  },
);

it("requires a session token and a project where the server does, before any request", async () => {
  const { client, requests } = fixture(() => Response.json({}));
  const blank = { sessionToken: " " };
  for (const run of [
    () => client.getCaptioningCapabilities(" "),
    () => client.proListProjectRoles("project", blank),
    () => client.proCreateProjectRole("project", role, blank),
    () => client.proCreateRoleBoundApiKey("project", roleKey, blank),
    () => client.ragRankedFullTextDocumentsAvailability("docs", { projectId: " " }),
    () => client.removeRoomItemAtRevision("room", "doc", 1.5),
  ]) {
    await expect(run()).rejects.toBeInstanceOf(ValidationError);
  }
  expect(requests).toEqual([]);
});

it("reports a stale deletion and a stale room revision with their own errors", async () => {
  const stale = fixture(() => Response.json({ error: { code: "stale_room_deletion", message: "m" } }, { status: 409 }));
  const conflict = await stale.client.restoreObservedRoom("room", restore).catch((cause: unknown) => cause);
  expect(conflict).toBeInstanceOf(ConflictError);
  expect(conflict).toMatchObject({ code: "stale_room_deletion" });

  const moved = fixture(() => Response.json({ error: "moved" }, { status: 412 }));
  await expect(moved.client.removeRoomItemAtRevision("room", "doc", 3)).rejects.toBeInstanceOf(PreconditionFailedError);
});

describe("listRooms cursor pagination", () => {
  const page = { rooms: [], total: 0, limit: 2, offset: 0, next_cursor: "next+/" };

  it("opts in on the first page and follows the cursor", async () => {
    const { client, requests } = fixture(() => Response.json(page));
    const first = await client.listRooms({ limit: 2, cursorPagination: true });
    expect(first.next_cursor).toBe("next+/");
    await client.listRooms({ limit: 2, cursor: "next+/" });
    await client.listRooms({ limit: 2, cursorPagination: false });
    expect(requests.map(({ url, headers }) => [url, headers.get("x-rooms-pagination")])).toEqual([
      ["https://pro.test/v1/rooms?limit=2", "cursor"],
      ["https://pro.test/v1/rooms?limit=2&cursor=next%2B%2F", null],
      ["https://pro.test/v1/rooms?limit=2", null],
    ]);
  });

  it("selects a project and a human session for one call", async () => {
    const { client, requests } = fixture(() => Response.json(page));
    await client.listRooms({ projectId: "project", sessionToken: "session" });
    expect(requests[0]?.headers.get("x-project-id")).toBe("project");
    expect(requests[0]?.headers.get("authorization")).toBe("Bearer session");
  });

  it.each([
    [{ cursor: "next" }, "cursor"],
    [{ cursorPagination: true }, "cursorPagination"],
  ])("refuses %o on Enterprise", async (params, method) => {
    const { client, requests } = fixture(() => Response.json(page), { target: "enterprise" });
    const error = await client.listRooms(params).catch((cause: unknown) => cause);
    expect(error).toBeInstanceOf(TierError);
    expect(error).toMatchObject({ method });
    expect(requests).toEqual([]);
  });
});

describe("downloadRoomItem at a room version", () => {
  const bytes = new Uint8Array([37, 80]);

  it("sends If-Match with the project and session, and stays retryable because it only reads", async () => {
    let answers = 0;
    const { client, requests } = fixture(
      () => ((answers += 1) === 1 ? Response.json({ error: "down" }, { status: 503 }) : new Response(bytes)),
      { retries: 1 },
    );
    expect(await client.downloadRoomItem("room/1", "doc/1", { ...scope, version: 4 })).toEqual(bytes);
    expect(requests).toHaveLength(2);
    for (const { url, headers } of requests) {
      expect(url).toBe("https://pro.test/v1/rooms/room%2F1/items/doc%2F1/download");
      expect(headers.get("if-match")).toBe('"4"');
      expect(headers.get("x-project-id")).toBe(PROJECT);
      expect(headers.get("authorization")).toBe(`Bearer ${SESSION}`);
    }
  });

  it("throws PreconditionFailedError once the room has changed", async () => {
    const { client } = fixture(() => Response.json({ error: "moved" }, { status: 412 }));
    await expect(client.downloadRoomItem("room", "doc", { version: 4 })).rejects.toBeInstanceOf(
      PreconditionFailedError,
    );
  });

  it.each<[Target, number | undefined, number]>([
    ["enterprise", 4, 0],
    ["enterprise", undefined, 1],
    ["pro", undefined, 1],
  ])("on %s with version %s sends %i requests and no If-Match", async (target, version, sent) => {
    const { client, requests } = fixture(() => new Response(bytes), { target });
    const download = client.downloadRoomItem("room", "doc", version === undefined ? {} : { version });
    if (sent === 0) await expect(download).rejects.toBeInstanceOf(TierError);
    else expect(await download).toEqual(bytes);
    expect(requests.map(({ headers }) => headers.get("if-match"))).toEqual(sent === 0 ? [] : [null]);
  });
});
