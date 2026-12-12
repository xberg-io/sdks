import { HttpResponse, http } from "msw";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { XbergClient } from "../src/client.js";
import { NotFoundError, TimeoutError, ValidationError } from "../src/errors.js";
import type { Job, JobResult } from "../src/types.js";
import { TEST_BASE_URL, createTestServer, url } from "./_helpers.js";

const server = createTestServer();

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const FIXED_NOW = "2026-05-09T10:00:00Z";

function makeJob(overrides: Partial<Job> & { id: string; status: Job["status"] }): Job {
  return {
    id: overrides.id,
    filename: overrides.filename ?? "x.pdf",
    status: overrides.status,
    created_at: overrides.created_at ?? FIXED_NOW,
    ...(overrides.result !== undefined ? { result: overrides.result } : {}),
  };
}

function makeClient(sleeps: number[] = []): XbergClient {
  const recorded = sleeps;
  return new XbergClient({
    apiKey: "k",
    baseUrl: TEST_BASE_URL,
    sleep: async (ms) => {
      recorded.push(ms);
    },
  });
}

describe("getJob", () => {
  it("fetches and returns the job record", async () => {
    server.use(
      http.get(url("/v1/jobs/job-1"), () =>
        HttpResponse.json(makeJob({ id: "job-1", status: "completed" }), { status: 200 }),
      ),
    );
    const client = makeClient();
    const job = await client.getJob("job-1");
    expect(job.id).toBe("job-1");
    expect(job.status).toBe("completed");
  });

  it("URL-encodes the job ID path segment", async () => {
    let receivedPath: string | null = null;
    server.use(
      http.get(url("/v1/jobs/:id"), ({ params, request }) => {
        receivedPath = new URL(request.url).pathname;
        return HttpResponse.json(makeJob({ id: String(params["id"]), status: "completed" }), {
          status: 200,
        });
      }),
    );
    const client = makeClient();
    await client.getJob("a/b c");
    expect(receivedPath).toBe("/v1/jobs/a%2Fb%20c");
  });
});

describe("cancelJob", () => {
  it("issues DELETE /v1/jobs/{id} and resolves to undefined on 204", async () => {
    let receivedMethod = "";
    let receivedPath: string | null = null;
    server.use(
      http.delete(url("/v1/jobs/:id"), ({ request }) => {
        receivedMethod = request.method;
        receivedPath = new URL(request.url).pathname;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    const result = await makeClient().cancelJob("job-1");
    expect(result).toBeUndefined();
    expect(receivedMethod).toBe("DELETE");
    expect(receivedPath).toBe("/v1/jobs/job-1");
  });

  it("retries a throttled delete after the server delay", async () => {
    let calls = 0;
    const delays: number[] = [];
    server.use(
      http.delete(url("/v1/jobs/job-1"), () => {
        calls += 1;
        return calls === 1
          ? HttpResponse.json({}, { status: 429, headers: { "Retry-After": "1" } })
          : new HttpResponse(null, { status: 204 });
      }),
    );
    let now = 0;
    const clock = vi.spyOn(Date, "now").mockImplementation(() => now);
    try {
      const client = new XbergClient({
        apiKey: "k",
        baseUrl: TEST_BASE_URL,
        sleep: async (delay) => {
          delays.push(delay);
          now += delay;
        },
      });
      await client.cancelJob("job-1");
    } finally {
      clock.mockRestore();
    }
    expect(calls).toBe(2);
    expect(delays).toHaveLength(1);
    expect(delays[0]).toBeGreaterThanOrEqual(1_000);
  });

  it.each([undefined, 60_000])(
    "honors a 45-second Retry-After only within the caller's %s ms cancel deadline",
    async (timeoutMs) => {
      let calls = 0;
      let now = 0;
      const delays: number[] = [];
      server.use(
        http.delete(url("/v1/jobs/job-1"), () => {
          calls += 1;
          return calls === 1
            ? HttpResponse.json({}, { status: 429, headers: { "Retry-After": "45" } })
            : new HttpResponse(null, { status: 204 });
        }),
      );
      const clock = vi.spyOn(Date, "now").mockImplementation(() => now);
      const jitter = vi.spyOn(Math, "random").mockReturnValue(0.1);
      try {
        const client = new XbergClient({
          apiKey: "k",
          baseUrl: TEST_BASE_URL,
          sleep: async (delay) => {
            delays.push(delay);
            now += delay;
          },
        });
        const cancel = client.cancelJob("job-1", timeoutMs === undefined ? {} : { timeoutMs });
        if (timeoutMs === undefined) {
          await expect(cancel).rejects.toBeInstanceOf(TimeoutError);
          expect(calls).toBe(1);
          expect(delays).toEqual([30_000]);
        } else {
          await expect(cancel).resolves.toBeUndefined();
          expect(calls).toBe(2);
          expect(delays).toEqual([45_010]);
        }
      } finally {
        jitter.mockRestore();
        clock.mockRestore();
      }
    },
  );

  it("stops a rate-limited cancel when the caller's signal aborts", async () => {
    const controller = new AbortController();
    const reason = new Error("stop cancelling");
    let calls = 0;
    server.use(
      http.delete(url("/v1/jobs/job-1"), () => {
        calls += 1;
        return HttpResponse.json({}, { status: 429, headers: { "Retry-After": "45" } });
      }),
    );
    const client = new XbergClient({
      apiKey: "k",
      baseUrl: TEST_BASE_URL,
      sleep: async () => {
        controller.abort(reason);
      },
    });
    await expect(client.cancelJob("job-1", { timeoutMs: 60_000, signal: controller.signal })).rejects.toBe(reason);
    expect(calls).toBe(1);
  });

  it("URL-encodes the job ID path segment", async () => {
    let receivedPath: string | null = null;
    server.use(
      http.delete(url("/v1/jobs/:id"), ({ request }) => {
        receivedPath = new URL(request.url).pathname;
        return new HttpResponse(null, { status: 204 });
      }),
    );
    await makeClient().cancelJob("a/b c");
    expect(receivedPath).toBe("/v1/jobs/a%2Fb%20c");
  });

  it("resolves to undefined even when the job is already terminal (idempotent 204)", async () => {
    server.use(http.delete(url("/v1/jobs/job-2"), () => new HttpResponse(null, { status: 204 })));
    await expect(makeClient().cancelJob("job-2")).resolves.toBeUndefined();
  });

  it("throws NotFoundError when the job does not exist", async () => {
    server.use(http.delete(url("/v1/jobs/missing"), () => HttpResponse.json({ error: "not found" }, { status: 404 })));
    await expect(makeClient().cancelJob("missing")).rejects.toBeInstanceOf(NotFoundError);
  });
});

describe("getJobResult", () => {
  const RESULT_BODY: JobResult = {
    job_id: "job-1",
    status: "partial_success",
    results: [{ content: "# Title", metadata: { pages: 2 }, structured_output: { invoice_id: "INV-7" } }],
    child_job_ids: ["job-1-a"],
    completed_at: "2026-05-09T10:05:00Z",
    errors: [
      {
        error_type: "unsupported_mime_type",
        message: "page 3 skipped",
        code: 415,
        index: 2,
        source: "ocr",
      },
    ],
  };

  it("parses the response as a JobResult with a populated results array", async () => {
    server.use(http.get(url("/v1/jobs/job-1/result"), () => HttpResponse.json(RESULT_BODY, { status: 200 })));
    const result: JobResult = await makeClient().getJobResult("job-1");

    expect(result.job_id).toBe("job-1");
    expect(result.status).toBe("partial_success");
    expect(result.results).toHaveLength(1);
    expect(result.results?.[0]).toEqual({
      content: "# Title",
      metadata: { pages: 2 },
      structured_output: { invoice_id: "INV-7" },
    });
    expect(result.child_job_ids).toEqual(["job-1-a"]);
    expect(result.completed_at).toBe("2026-05-09T10:05:00Z");
    expect(result.errors?.[0]).toEqual({
      error_type: "unsupported_mime_type",
      message: "page 3 skipped",
      code: 415,
      index: 2,
      source: "ocr",
    });
  });

  it("is ungated: it works against the pro target as well as enterprise", async () => {
    const proUrl = "https://pro.example.test";
    server.use(http.get(`${proUrl}/v1/jobs/job-1/result`, () => HttpResponse.json(RESULT_BODY, { status: 200 })));
    const client = new XbergClient({ apiKey: "k", baseUrl: proUrl, target: "pro" });
    const result = await client.getJobResult("job-1");
    expect(result.results).toHaveLength(1);
  });

  it("URL-encodes the job ID path segment", async () => {
    let receivedPath: string | null = null;
    server.use(
      http.get(url("/v1/jobs/:id/result"), ({ request }) => {
        receivedPath = new URL(request.url).pathname;
        return HttpResponse.json({ job_id: "a/b c", status: "completed" }, { status: 200 });
      }),
    );
    await makeClient().getJobResult("a/b c");
    expect(receivedPath).toBe("/v1/jobs/a%2Fb%20c/result");
  });
});

describe("waitForJob", () => {
  it("returns immediately when the first poll already shows completed", async () => {
    server.use(
      http.get(url("/v1/jobs/job-1"), () =>
        HttpResponse.json(makeJob({ id: "job-1", status: "completed" }), { status: 200 }),
      ),
    );
    const client = makeClient();
    const result = await client.waitForJob("job-1");
    expect(result.status).toBe("completed");
  });

  it("polls until the job reaches a terminal status", async () => {
    let calls = 0;
    server.use(
      http.get(url("/v1/jobs/job-1"), () => {
        calls += 1;
        const status: Job["status"] = calls < 3 ? "processing" : "completed";
        return HttpResponse.json(makeJob({ id: "job-1", status }), { status: 200 });
      }),
    );
    const client = makeClient();
    const result = await client.waitForJob("job-1", { pollIntervalMs: 5 });
    expect(result.status).toBe("completed");
    expect(calls).toBe(3);
  });

  it("treats partial_success as a successful terminal status", async () => {
    server.use(
      http.get(url("/v1/jobs/job-1"), () =>
        HttpResponse.json(makeJob({ id: "job-1", status: "partial_success" }), { status: 200 }),
      ),
    );
    const client = makeClient();
    const result = await client.waitForJob("job-1");
    expect(result.status).toBe("partial_success");
  });

  it("throws XbergError when the job ends as failed", async () => {
    server.use(
      http.get(url("/v1/jobs/job-1"), () =>
        HttpResponse.json(makeJob({ id: "job-1", status: "failed" }), { status: 200 }),
      ),
    );
    const client = makeClient();
    await expect(client.waitForJob("job-1")).rejects.toThrow(/failed/);
  });

  it("throws XbergError when the job ends as cancelled", async () => {
    server.use(
      http.get(url("/v1/jobs/job-1"), () =>
        HttpResponse.json(makeJob({ id: "job-1", status: "cancelled" }), { status: 200 }),
      ),
    );
    const client = makeClient();
    await expect(client.waitForJob("job-1")).rejects.toThrow(/cancelled/);
  });

  it("throws TimeoutError when the wait deadline is exceeded", async () => {
    server.use(
      http.get(url("/v1/jobs/job-timeout"), () =>
        HttpResponse.json(makeJob({ id: "job-timeout", status: "processing" }), { status: 200 }),
      ),
    );
    const client = makeClient();
    await expect(client.waitForJob("job-timeout", { timeoutMs: 1, pollIntervalMs: 1 })).rejects.toBeInstanceOf(
      TimeoutError,
    );
  });

  it("uses exponential backoff between polls by default", async () => {
    const recorded: number[] = [];
    let calls = 0;
    server.use(
      http.get(url("/v1/jobs/job-1"), () => {
        calls += 1;
        const status: Job["status"] = calls < 4 ? "processing" : "completed";
        return HttpResponse.json(makeJob({ id: "job-1", status }), { status: 200 });
      }),
    );
    const client = new XbergClient({
      apiKey: "k",
      baseUrl: TEST_BASE_URL,
      sleep: async (ms) => {
        recorded.push(ms);
      },
    });
    await client.waitForJob("job-1", { pollIntervalMs: 10 });
    expect(recorded).toEqual([10, 20, 40]);
  });

  it("uses constant intervals when backoff: 'constant' is set", async () => {
    const recorded: number[] = [];
    let calls = 0;
    server.use(
      http.get(url("/v1/jobs/job-1"), () => {
        calls += 1;
        const status: Job["status"] = calls < 4 ? "processing" : "completed";
        return HttpResponse.json(makeJob({ id: "job-1", status }), { status: 200 });
      }),
    );
    const client = new XbergClient({
      apiKey: "k",
      baseUrl: TEST_BASE_URL,
      sleep: async (ms) => {
        recorded.push(ms);
      },
    });
    await client.waitForJob("job-1", { pollIntervalMs: 10, backoff: "constant" });
    expect(recorded).toEqual([10, 10, 10]);
  });

  it("deduplicates UUID forms, polls only pending IDs, and preserves result order", async () => {
    const first = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa";
    const aliases = [first, first.toUpperCase().replaceAll("-", ""), `{${first}}`, `URN:UUID:${first.toUpperCase()}`];
    const second = "bbbbbbbb-2222-2222-2222-bbbbbbbbbbbb";
    const batches: string[][] = [];
    const detailIds: string[] = [];
    server.use(
      http.post(url("/v1/jobs/status"), async ({ request }) => {
        const { job_ids: ids } = (await request.json()) as { job_ids: string[] };
        batches.push(ids);
        const canonicalIds = [...new Set(ids.map((id) => (aliases.includes(id) ? first : id)))];
        return HttpResponse.json({
          jobs: canonicalIds.map((id) => ({
            id,
            status: id === second && batches.length === 1 ? "processing" : "completed",
          })),
        });
      }),
      http.get(url("/v1/jobs/:id"), ({ params }) => {
        const id = String(params["id"]);
        detailIds.push(id);
        return HttpResponse.json(makeJob({ id, status: "completed" }));
      }),
    );

    const results = await makeClient().waitForJobs([first, second, ...aliases.slice(1)]);

    expect(results.map((result) => result.id)).toEqual([first, second, first, first, first]);
    expect(batches).toEqual([[first, second], [second]]);
    expect(detailIds).toEqual([first, second]);
  });

  it.each([
    "aaaaaaaa1111-1111-1111-aaaaaaaaaaaa",
    "{aaaaaaaa111111111111aaaaaaaaaaaa}",
    "urn:uuid:aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa\n",
  ])("leaves malformed job ID %j for server validation", async (invalidId) => {
    const batches: string[][] = [];
    server.use(
      http.post(url("/v1/jobs/status"), async ({ request }) => {
        const { job_ids: ids } = (await request.json()) as { job_ids: string[] };
        batches.push(ids);
        return HttpResponse.json({ error: { code: "validation_error" } }, { status: 422 });
      }),
    );
    await expect(makeClient().waitForJobs([invalidId])).rejects.toMatchObject({
      constructor: ValidationError,
      status: 422,
      code: "validation_error",
    });
    expect(batches).toEqual([[invalidId]]);
  });

  it.each([40_000, 100_000])("respects a 65-second Retry-After with a %i ms deadline", async (timeoutMs) => {
    const id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa";
    let now = 0;
    let requests = 0;
    const delays: number[] = [];
    const clock = vi.spyOn(Date, "now").mockImplementation(() => now);
    const jitter = vi.spyOn(Math, "random").mockReturnValue(0.1);
    try {
      server.use(
        http.post(url("/v1/jobs/status"), () => {
          requests += 1;
          return requests === 1
            ? HttpResponse.json({}, { status: 429, headers: { "Retry-After": "65" } })
            : HttpResponse.json({ jobs: [{ id, status: "completed" }] });
        }),
        http.get(url(`/v1/jobs/${id}`), () => HttpResponse.json(makeJob({ id, status: "completed" }))),
      );
      const client = new XbergClient({
        apiKey: "k",
        baseUrl: TEST_BASE_URL,
        sleep: async (delay) => {
          delays.push(delay);
          now += delay;
        },
      });
      if (timeoutMs < 65_000) {
        await expect(client.waitForJobs([id], { timeoutMs })).rejects.toBeInstanceOf(TimeoutError);
      } else {
        expect((await client.waitForJobs([id], { timeoutMs }))[0]?.id).toBe(id);
      }
      expect(delays).toEqual([Math.min(timeoutMs, 65_010)]);
      expect(requests).toBe(timeoutMs < 65_000 ? 1 : 2);
    } finally {
      jitter.mockRestore();
      clock.mockRestore();
    }
  });

  it("bounds body reads even when the fetch implementation ignores the abort signal", async () => {
    vi.useFakeTimers();
    try {
      const id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa";
      const fetchImpl = vi.fn(async () => {
        const body = new ReadableStream<Uint8Array>({
          start(controller) {
            setTimeout(() => {
              controller.enqueue(new TextEncoder().encode(JSON.stringify(makeJob({ id, status: "completed" }))));
              controller.close();
            }, 60);
          },
        });
        return new Response(body, { status: 200 });
      });
      const client = new XbergClient({ apiKey: "k", baseUrl: TEST_BASE_URL, fetch: fetchImpl });
      const check = expect(client.waitForJob(id, { timeoutMs: 20 })).rejects.toBeInstanceOf(TimeoutError);
      await vi.advanceTimersByTimeAsync(60);
      await check;
      expect(fetchImpl).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("keeps configured gateway retries after a deadline-driven 429", async () => {
    const id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa";
    const statuses = [429, 503, 200];
    const delays: number[] = [];
    let now = Date.now();
    const clock = vi.spyOn(Date, "now").mockImplementation(() => now);
    const jitter = vi.spyOn(Math, "random").mockReturnValue(0);
    try {
      const client = new XbergClient({
        apiKey: "k",
        baseUrl: TEST_BASE_URL,
        retries: 1,
        fetch: async (_url, init) => {
          if (init?.method === "GET") return Response.json(makeJob({ id, status: "completed" }));
          const status = statuses.shift();
          if (status === 429) {
            const body = new ReadableStream({
              start(controller) {
                controller.error(new Error("truncated rate limit response"));
              },
            });
            return new Response(body, { status, headers: { "Retry-After": "1" } });
          }
          if (status === 503) return Response.json({}, { status });
          return Response.json({ jobs: [{ id, status: "completed" }] });
        },
        sleep: async (delay) => {
          delays.push(delay);
          now += delay;
        },
      });
      await expect(client.waitForJobs([id])).resolves.toEqual([
        { ...makeJob({ id, status: "completed" }), job_type: "extraction" },
      ]);
      expect(statuses).toEqual([]);
      expect(delays).toEqual([1_000, 200]);
    } finally {
      jitter.mockRestore();
      clock.mockRestore();
    }
  });

  it("does not send early if the cooldown sleeper returns before its timer", async () => {
    let now = 0;
    const clock = vi.spyOn(Date, "now").mockImplementation(() => now);
    const jitter = vi.spyOn(Math, "random").mockReturnValue(0.12345);
    try {
      const sends: number[] = [];
      const client = new XbergClient({
        apiKey: "k",
        baseUrl: TEST_BASE_URL,
        fetch: async () => {
          sends.push(now);
          return sends.length === 1
            ? new Response(null, { status: 429, headers: { "Retry-After": "1" } })
            : Response.json(makeJob({ id: "job-1", status: "completed" }));
        },
        sleep: async (delay) => {
          const elapsed = Math.floor(Math.min(delay, 500));
          if (elapsed === 0) throw new Error("timer would not advance");
          now += elapsed;
        },
      });
      expect((await client.waitForJob("job-1")).status).toBe("completed");
      expect(sends).toEqual([0, 1_013]);
    } finally {
      jitter.mockRestore();
      clock.mockRestore();
    }
  });

  it("splits a cooldown longer than the platform timer limit without calling early", async () => {
    let now = 0;
    const clock = vi.spyOn(Date, "now").mockImplementation(() => now);
    const jitter = vi.spyOn(Math, "random").mockReturnValue(0);
    try {
      const delays: number[] = [];
      const client = new XbergClient({
        apiKey: "k",
        baseUrl: TEST_BASE_URL,
        fetch: async () => {
          if (now === 0) return new Response(null, { status: 429, headers: { "Retry-After": "3000000" } });
          return Response.json(makeJob({ id: "job-1", status: "completed" }));
        },
        sleep: async (delay) => {
          delays.push(delay);
          now += delay;
        },
      });
      expect((await client.waitForJob("job-1", { timeoutMs: 3_000_000_010 })).status).toBe("completed");
      expect(now).toBe(3_000_000_000);
      expect(delays).toEqual([2_147_483_647, 852_516_353]);
    } finally {
      jitter.mockRestore();
      clock.mockRestore();
    }
  });

  it("shares a polling cooldown with concurrent waits while cancellation still reaches the server", async () => {
    vi.useFakeTimers();
    const jitter = vi.spyOn(Math, "random").mockReturnValue(0);
    try {
      const firstId = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa";
      const secondId = "bbbbbbbb-1111-1111-1111-bbbbbbbbbbbb";
      const attempts: string[] = [];
      const started = Date.now();
      const fetchImpl = vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
        const path = new URL(String(input)).pathname;
        attempts.push(`${init?.method} ${path}`);
        if (init?.method === "DELETE") return new Response(null, { status: 204 });
        if (path === "/v1/jobs/status") return Response.json({ jobs: [{ id: secondId, status: "completed" }] });
        if (path.endsWith(firstId) && Date.now() - started < 65_000) {
          return new Response(null, { status: 429, headers: { "Retry-After": "65" } });
        }
        const id = path.endsWith(firstId) ? firstId : secondId;
        return Response.json(makeJob({ id, status: "completed" }));
      });
      const client = new XbergClient({ apiKey: "k", baseUrl: TEST_BASE_URL, fetch: fetchImpl });
      const first = client.waitForJob(firstId, { timeoutMs: 120_000 });
      await vi.advanceTimersByTimeAsync(0);
      expect(attempts).toEqual([`GET /v1/jobs/${firstId}`]);

      const second = client.waitForJobs([secondId], { timeoutMs: 100 }).catch((error: unknown) => error);
      await client.cancelJob(secondId);
      await vi.advanceTimersByTimeAsync(100);
      expect(await second).toBeInstanceOf(TimeoutError);
      expect(attempts).toEqual([`GET /v1/jobs/${firstId}`, `DELETE /v1/jobs/${secondId}`]);
      await vi.advanceTimersByTimeAsync(64_899);
      expect(attempts).toHaveLength(2);
      await vi.advanceTimersByTimeAsync(1);
      expect((await first).id).toBe(firstId);
      expect(attempts).toEqual([`GET /v1/jobs/${firstId}`, `DELETE /v1/jobs/${secondId}`, `GET /v1/jobs/${firstId}`]);
    } finally {
      jitter.mockRestore();
      vi.useRealTimers();
    }
  });

  it("uses independent jitter after the shared polling floor", async () => {
    vi.useFakeTimers();
    const jitter = vi.spyOn(Math, "random").mockReturnValueOnce(0.1).mockReturnValueOnce(0.5);
    try {
      const firstId = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa";
      const secondId = "bbbbbbbb-1111-1111-1111-bbbbbbbbbbbb";
      const sends: Array<[string, number]> = [];
      const started = Date.now();
      const client = new XbergClient({
        apiKey: "k",
        baseUrl: TEST_BASE_URL,
        fetch: async (input) => {
          const id = new URL(String(input)).pathname.split("/").at(-1) ?? "";
          sends.push([id, Date.now() - started]);
          if (sends.length === 1) return new Response(null, { status: 429, headers: { "Retry-After": "1" } });
          return Response.json(makeJob({ id, status: "completed" }));
        },
      });
      const first = client.waitForJob(firstId);
      await vi.advanceTimersByTimeAsync(0);
      const second = client.waitForJob(secondId);
      await vi.advanceTimersByTimeAsync(1_050);
      expect((await Promise.all([first, second])).map((job) => job.id)).toEqual([firstId, secondId]);
      expect(sends).toEqual([
        [firstId, 0],
        [firstId, 1_010],
        [secondId, 1_050],
      ]);
    } finally {
      jitter.mockRestore();
      vi.useRealTimers();
    }
  });

  it("shares cancellation cooldown without delaying polling", async () => {
    vi.useFakeTimers();
    const jitter = vi.spyOn(Math, "random").mockReturnValue(0);
    try {
      const firstId = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa";
      const secondId = "bbbbbbbb-1111-1111-1111-bbbbbbbbbbbb";
      const calls: string[] = [];
      const started = Date.now();
      const fetchImpl = vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
        const path = new URL(String(input)).pathname;
        calls.push(`${init?.method} ${path}`);
        if (init?.method === "GET") return Response.json(makeJob({ id: secondId, status: "completed" }));
        if (Date.now() - started < 65_000) {
          return new Response(null, { status: 429, headers: { "Retry-After": "65" } });
        }
        return new Response(null, { status: 204 });
      });
      const client = new XbergClient({ apiKey: "k", baseUrl: TEST_BASE_URL, fetch: fetchImpl, timeoutMs: 120_000 });
      const first = client.cancelJob(firstId);
      await vi.advanceTimersByTimeAsync(0);
      const second = client.cancelJob(secondId);
      expect((await client.waitForJob(secondId)).id).toBe(secondId);
      await vi.advanceTimersByTimeAsync(64_999);
      expect(calls).toEqual([`DELETE /v1/jobs/${firstId}`, `GET /v1/jobs/${secondId}`]);
      await vi.advanceTimersByTimeAsync(1);
      await Promise.all([first, second]);
      expect(calls.slice(2).sort()).toEqual([`DELETE /v1/jobs/${firstId}`, `DELETE /v1/jobs/${secondId}`]);
    } finally {
      jitter.mockRestore();
      vi.useRealTimers();
    }
  });

  it("keeps a received cooldown even when its original caller has timed out", async () => {
    vi.useFakeTimers();
    try {
      const sends: string[] = [];
      const client = new XbergClient({
        apiKey: "k",
        baseUrl: TEST_BASE_URL,
        fetch: async (input) => {
          sends.push(new URL(String(input)).pathname);
          if (sends.length > 1) return Response.json(makeJob({ id: "another", status: "completed" }));
          await new Promise<void>((resolve) => {
            setTimeout(resolve, 30);
          });
          return new Response(null, { status: 429, headers: { "Retry-After": "65" } });
        },
      });
      const first = client.waitForJob("late-response", { timeoutMs: 20 }).catch((error: unknown) => error);
      await vi.advanceTimersByTimeAsync(30);
      expect(await first).toBeInstanceOf(TimeoutError);
      const later = client.waitForJob("another", { timeoutMs: 20 }).catch((error: unknown) => error);
      await vi.advanceTimersByTimeAsync(20);
      expect(await later).toBeInstanceOf(TimeoutError);
      expect(sends).toEqual(["/v1/jobs/late-response"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("includes project tier discovery in the cancellation deadline", async () => {
    vi.useFakeTimers();
    try {
      const sends: string[] = [];
      const client = new XbergClient({
        apiKey: "k",
        baseUrl: TEST_BASE_URL,
        timeoutMs: 20,
        fetch: async (input) => {
          const path = new URL(String(input)).pathname;
          sends.push(path);
          if (path !== "/healthz") return new Response(null, { status: 204 });
          await new Promise<void>((resolve) => {
            setTimeout(resolve, 30);
          });
          return Response.json({ tier: "pro" });
        },
      });
      const result = client.cancelJob("job-1", { projectId: "selected" }).catch((error: unknown) => error);
      await vi.advanceTimersByTimeAsync(30);
      expect(await result).toBeInstanceOf(TimeoutError);
      expect(sends).toEqual(["/healthz"]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("uses paced single reads only on the canonical method refusal", async () => {
    const ids = ["aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa", "bbbbbbbb-2222-2222-2222-bbbbbbbbbbbb"];
    const sleeps: number[] = [];
    const calls: string[] = [];
    server.use(
      http.post(url("/v1/jobs/status"), () => {
        calls.push("batch");
        return HttpResponse.json({ error: { code: "method_not_allowed" } }, { status: 405 });
      }),
      http.get(url("/v1/jobs/:id"), ({ params }) => {
        const id = String(params["id"]);
        calls.push(id);
        return HttpResponse.json(makeJob({ id, status: "completed" }));
      }),
    );
    expect((await makeClient(sleeps).waitForJobs(ids)).map((job) => job.id)).toEqual(ids);
    expect(calls).toEqual(["batch", ...ids]);
    expect(sleeps).toEqual([200]);
  });

  it("surfaces authentication failure without probing individual jobs", async () => {
    let requests = 0;
    server.use(
      http.post(url("/v1/jobs/status"), () => {
        requests += 1;
        return HttpResponse.json({ error: { code: "unauthorized" } }, { status: 401 });
      }),
    );
    await expect(makeClient().waitForJobs(["aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"])).rejects.toMatchObject({
      status: 401,
      code: "unauthorized",
    });
    expect(requests).toBe(1);
  });

  it("falls back to paced single reads on the router's own Not Found", async () => {
    const id = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa";
    const calls: string[] = [];
    server.use(
      http.post(url("/v1/jobs/status"), () => {
        calls.push("batch");
        return HttpResponse.json({ error: { code: "not_found", message: "Not Found" } }, { status: 404 });
      }),
      http.get(url(`/v1/jobs/${id}`), () => {
        calls.push(id);
        return HttpResponse.json(makeJob({ id, status: "completed" }));
      }),
    );
    expect((await makeClient().waitForJobs([id])).map((job) => job.id)).toEqual([id]);
    expect(calls).toEqual(["batch", id]);
  });

  it.each([
    [404, { code: "job_not_found", message: "job not found" }],
    [404, { code: "not_found", message: "project not found" }],
    [405, { code: "job_route_disabled", message: "Method Not Allowed" }],
  ])("does not fall back on an application %i error %j", async (status, error) => {
    const calls: string[] = [];
    server.use(
      http.post(url("/v1/jobs/status"), () => {
        calls.push("batch");
        return HttpResponse.json({ error }, { status });
      }),
    );
    await expect(makeClient().waitForJobs(["aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"])).rejects.toMatchObject({
      status,
      code: error.code,
    });
    expect(calls).toEqual(["batch"]);
  });

  it.each([{ target: "enterprise" as const }, {}])(
    "waits in batches and cancels on Enterprise (%j)",
    async (targetOption) => {
      const ids = ["aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa", "bbbbbbbb-2222-2222-2222-bbbbbbbbbbbb"];
      const calls: string[] = [];
      server.use(
        http.post(url("/v1/jobs/status"), async ({ request }) => {
          const body = (await request.json()) as { job_ids: string[] };
          calls.push(`batch ${JSON.stringify(body)}`);
          return HttpResponse.json({ jobs: body.job_ids.map((id) => ({ id, status: "completed" })) });
        }),
        http.get(url("/v1/jobs/:id"), ({ params }) => {
          const id = String(params["id"]);
          calls.push(`GET ${id}`);
          return HttpResponse.json(makeJob({ id, status: "completed" }));
        }),
        http.delete(url("/v1/jobs/:id"), ({ params }) => {
          calls.push(`DELETE ${String(params["id"])}`);
          return new HttpResponse(null, { status: 204 });
        }),
      );
      const client = new XbergClient({ apiKey: "k", baseUrl: TEST_BASE_URL, ...targetOption });
      expect((await client.waitForJobs(ids)).map((job) => job.id)).toEqual(ids);
      await client.cancelJob(ids[1] ?? "");
      expect(calls[0]).toBe(`batch ${JSON.stringify({ job_ids: ids })}`);
      expect(calls.slice(1, 3).sort()).toEqual([`GET ${ids[0]}`, `GET ${ids[1]}`]);
      expect(calls.slice(3)).toEqual([`DELETE ${ids[1]}`]);
    },
  );

  it("chunks an active set into 100 IDs and treats a null entry as not found", async () => {
    const ids = Array.from(
      { length: 101 },
      (_, index) => `aaaaaaaa-1111-1111-1111-${index.toString().padStart(12, "0")}`,
    );
    const batches: string[][] = [];
    server.use(
      http.post(url("/v1/jobs/status"), async ({ request }) => {
        const { job_ids: batch } = (await request.json()) as { job_ids: string[] };
        batches.push(batch);
        return HttpResponse.json({
          jobs: batch.map((id) => ({ id, status: batches.length === 1 ? "processing" : null })),
        });
      }),
    );
    await expect(makeClient().waitForJobs(ids)).rejects.toMatchObject({
      constructor: NotFoundError,
      code: "job_not_found",
    });
    expect(batches).toEqual([ids.slice(0, 100), ids.slice(100)]);
  });

  it("does not start another request after cancellation during a retry cooldown", async () => {
    const controller = new AbortController();
    const reason = new Error("cancel wait");
    let requests = 0;
    server.use(
      http.post(url("/v1/jobs/status"), () => {
        requests += 1;
        return HttpResponse.json({}, { status: 429, headers: { "Retry-After": "65" } });
      }),
    );
    const client = new XbergClient({
      baseUrl: TEST_BASE_URL,
      sleep: async () => {
        controller.abort(reason);
      },
    });
    await expect(
      client.waitForJobs(["aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa"], {
        signal: controller.signal,
      }),
    ).rejects.toBe(reason);
    expect(requests).toBe(1);
  });

  it("does not replay a direct extraction after the response is lost", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockRejectedValue(new Error("response lost after send"));
    const client = new XbergClient({ baseUrl: TEST_BASE_URL, retries: 2, fetch: fetchImpl });
    await expect(client.extract({ file: new Uint8Array([1]) })).rejects.toThrow("Network error");
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });
});
