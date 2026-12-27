import { describe, expect, it, vi } from "vitest";
import { type ProjectSelection, type Target, TierError, XbergClient } from "../src/index.js";

const PROJECT = "11111111-1111-4111-8111-111111111111";
const BODY = { name: "docs" };
const RAG = "/v1/rag/collections/group%2Fa";

type Call = (client: XbergClient, options?: ProjectSelection) => Promise<unknown>;
const operations: [string, string, Call, object?][] = [
  ["GET", "/v1/rag/collections", (c, o) => c.listRagCollections(o)],
  ["POST", "/v1/rag/collections", (c, o) => c.createRagCollection(BODY, o), BODY],
  ["GET", RAG, (c, o) => c.getRagCollection("group/a", o)],
  ["DELETE", RAG, (c, o) => c.deleteRagCollection("group/a", o)],
  ["GET", `${RAG}/documents`, (c, o) => c.listRagDocuments("group/a", o)],
  ["POST", `${RAG}/documents`, (c, o) => c.addRagDocuments("group/a", BODY, o), BODY],
  ["DELETE", `${RAG}/documents`, (c, o) => c.deleteRagDocuments("group/a", BODY, o), BODY],
  ["POST", `${RAG}/documents/d%2F1/reindex`, (c, o) => c.reindexRagDocument("group/a", "d/1", undefined, o)],
  ["POST", `${RAG}/documents/d%2F1/reindex`, (c, o) => c.reindexRagDocument("group/a", "d/1", BODY, o), BODY],
  ["GET", `${RAG}/ranked-full-text-availability`, (c, o) => c.ragRankedFullTextAvailability("group/a", o)],
  [
    "POST",
    `${RAG}/retrieve-ranked-full-text`,
    (c, o) => c.ragRetrieveRankedFullText("group/a", { query: "x" }, o),
    { query: "x" },
  ],
  ["POST", `${RAG}/retrieve`, (c, o) => c.ragRetrieve("group/a", BODY, o), BODY],
  ["POST", `${RAG}/migrate-embeddings`, (c, o) => c.migrateRagEmbeddings("group/a", BODY, o), BODY],
  ["GET", `${RAG}/migrate-embeddings/j%2F1`, (c, o) => c.getRagMigrationJob("group/a", "j/1", o)],
  ["GET", "/v1/rag/jobs/j%2F1", (c, o) => c.getRagJob("j/1", o)],
  ["GET", "/v1/rag/embedding-presets", (c, o) => c.listManagedEmbeddingPresets(o)],
];

function fixture(target: Target) {
  const requests: Request[] = [];
  const fetch = vi.fn<typeof globalThis.fetch>(async (input, init) => {
    requests.push(new Request(input, init));
    return Response.json({});
  });
  const headers = { "x-project-id": "default" };
  return { client: new XbergClient({ baseUrl: "https://data.test", target, headers, fetch }), requests };
}

describe.each(operations)("%s %s", (method, path, call, body) => {
  it.each([
    [{ projectId: PROJECT }, PROJECT],
    [undefined, "default"],
  ])("with %o selects project %s", async (options, project) => {
    const { client, requests } = fixture("pro");
    await call(client, options);
    expect(requests).toHaveLength(1);
    const [request] = requests;
    expect([request?.method, new URL(request?.url ?? "").pathname]).toEqual([method, path]);
    expect(request?.headers.get("x-project-id")).toBe(project);
    const text = (await request?.text()) ?? "";
    expect(text === "" ? undefined : JSON.parse(text)).toEqual(body);
  });

  it("refuses a project on Enterprise before any request", async () => {
    const { client, requests } = fixture("enterprise");
    const error = await call(client, { projectId: PROJECT }).catch((cause: unknown) => cause);
    expect(error).toBeInstanceOf(TierError);
    expect(error).toMatchObject({ method: "projectId", required: "pro", actual: "enterprise" });
    expect(requests).toEqual([]);
  });
});

it("sends the body as it was at the call, even if the caller reuses the object", async () => {
  const { client, requests } = fixture("pro");
  const body = { query: "first" };
  const pending = client.ragRetrieve("docs", body, { projectId: PROJECT });
  body.query = "second";
  await pending;
  expect(await requests[0]?.json()).toEqual({ query: "first" });
});
