import { describe, expect, it, vi } from "vitest";
import { XbergClient } from "../src/index.js";

const JOB_ID = "22222222-2222-4222-8222-222222222222";
const JOB = {
  id: JOB_ID,
  job_type: "extraction",
  filename: "invoice.pdf",
  mime_type: "application/pdf",
  created_at: "2026-12-27T00:00:00Z",
  status: "completed_with_errors",
};

function pro(fetch: typeof globalThis.fetch): XbergClient {
  return new XbergClient({ baseUrl: "https://pro.test", target: "pro", sleep: async () => {}, fetch });
}

describe("completed_with_errors", () => {
  const answer = async (input: string | URL | Request): Promise<Response> => {
    const { pathname } = new URL(String(input));
    if (pathname === "/v1/extract") return Response.json({ job_ids: [JOB_ID] }, { status: 202 });
    if (pathname === "/v1/jobs/status") return Response.json({ jobs: [{ id: JOB_ID, status: JOB.status }] });
    return Response.json(JOB);
  };
  const waits: [string, (client: XbergClient) => Promise<unknown>, unknown, number][] = [
    ["waitForJob", (client) => client.waitForJob(JOB_ID, { timeoutMs: 200 }), JOB, 1],
    ["waitForJobs", (client) => client.waitForJobs([JOB_ID], { timeoutMs: 200 }), [JOB], 2],
    ["extractAndWait", (client) => client.extractAndWait({ file: new Uint8Array([1]), timeoutMs: 200 }), JOB, 2],
  ];

  it.each(waits)("ends %s and returns the job", async (_name, wait, expected, requests) => {
    const fetch = vi.fn<typeof globalThis.fetch>(answer);
    await expect(wait(pro(fetch))).resolves.toEqual(expected);
    expect(fetch).toHaveBeenCalledTimes(requests);
  });
});
