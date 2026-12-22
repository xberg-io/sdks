import { describe, expect, it, vi } from "vitest";
import { type Target, XbergClient } from "../src/index.js";

const PROJECT = "11111111-1111-4111-8111-111111111111";
const COLLECTION = "33333333-3333-4333-8333-333333333333";
const JOB = "01ARZ3NDEKTSV4RRFFQ69G5FAV";
const ACCEPTED = { job_id: JOB, document_id: PROJECT, status: "pending", poll: `/v1/rag/lexical-jobs/${JOB}` };
const STATUS = { job_id: JOB, kind: "ingest", state: "completed", created_at: "2026-12-22T00:00:00Z" };

function client(target: Target, responses: Response[], retries = 0) {
  const requests: Request[] = [];
  const fetch = vi.fn<typeof globalThis.fetch>(async (input, init) => {
    requests.push(new Request(input, init));
    const next = responses.shift();
    if (next === undefined) throw new Error("Unexpected request");
    return next;
  });
  const instance = new XbergClient({ baseUrl: "https://data.test", target, fetch, retries });
  return { instance, requests };
}

describe("lexical intake", () => {
  it.each(["enterprise", "pro"] as const)("submits and polls on %s", async (target) => {
    const { instance, requests } = client(target, [Response.json(ACCEPTED, { status: 202 }), Response.json(STATUS)]);
    const selection = target === "pro" ? { projectId: PROJECT } : {};

    const body = { job_id: JOB, text: "hello" };
    expect(await instance.createRagLexicalDocument(COLLECTION, body, selection)).toEqual(ACCEPTED);
    expect(await instance.getRagLexicalJob(JOB, selection)).toEqual(STATUS);

    expect(requests.map((request) => `${request.method} ${new URL(request.url).pathname}`)).toEqual([
      `POST /v1/rag/lexical-collections/${COLLECTION}/documents`,
      `GET /v1/rag/lexical-jobs/${JOB}`,
    ]);
    expect(await requests[0]?.json()).toEqual(body);
    for (const request of requests) {
      expect(request.headers.get("x-project-id")).toBe(target === "pro" ? PROJECT : null);
    }
  });

  it("replays a submission whose registration was not confirmed", async () => {
    const { instance, requests } = client(
      "enterprise",
      [new Response(null, { status: 503, headers: { "Retry-After": "0" } }), Response.json(ACCEPTED, { status: 202 })],
      1,
    );
    await instance.createRagLexicalDocument(COLLECTION, { job_id: JOB, text: "hello" });
    expect(requests).toHaveLength(2);
  });

  it("sends the submission as it was when called, even if the caller reuses the object", async () => {
    const { instance, requests } = client("pro", [
      Response.json({ tier: "pro" }),
      Response.json(ACCEPTED, { status: 202 }),
    ]);
    const body = { job_id: JOB, text: "hello" };
    const pending = instance.createRagLexicalDocument(COLLECTION, body, { projectId: PROJECT });
    body.text = "changed";
    await pending;
    expect(await requests.at(-1)?.json()).toEqual({ job_id: JOB, text: "hello" });
  });

  it("reports why a job failed", async () => {
    const { instance } = client("enterprise", [
      Response.json({ job_type: "extraction", id: "job-1", status: "failed", filename: "a.pdf", error: "no text" }),
    ]);
    await expect(instance.waitForJob("job-1")).rejects.toThrow("Job job-1 ended with status failed: no text");
  });
});
