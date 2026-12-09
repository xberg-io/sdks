import { expect, it } from "vitest";
import { TimeoutError, ValidationError, XbergClient } from "../src/index.js";

const origin = "https://data.example.test";
const firstId = "11111111-1111-4111-8111-111111111111";
const batchPath = "/v1/jobs/status";

function completeJob(id: string): Response {
  return Response.json({ id, job_type: "extraction", status: "completed" });
}

async function observe<T>(promise: Promise<T>): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    return await Promise.race([
      promise,
      new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error("Timed out observing the test event")), 300);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

it.each(["deadline", "abort"] as const)("releases a scoped wait on %s during shared tier discovery", async (mode) => {
  const health = Promise.withResolvers<Response>();
  const controller = new AbortController();
  const stopped = new Error("stop this wait");
  let probes = 0;
  let probeSignal: AbortSignal | undefined;
  const client = new XbergClient({
    baseUrl: origin,
    fetch: async (input, init) => {
      const url = new URL(String(input));
      if (url.pathname === "/healthz") {
        probes += 1;
        probeSignal = init?.signal ?? undefined;
        return health.promise;
      }
      if (url.pathname === batchPath) return Response.json({ jobs: [{ id: firstId, status: "completed" }] });
      return completeJob(firstId);
    },
  });
  const first = client.waitForJob(firstId, {
    projectId: "tenant",
    timeoutMs: mode === "deadline" ? 30 : 1000,
    signal: controller.signal,
  });
  const second = client.waitForJobs([firstId], { projectId: "tenant", timeoutMs: 2000 });
  const outcome = first.then(
    () => undefined,
    (error: unknown) => error,
  );
  if (mode === "abort") controller.abort(stopped);

  try {
    const error = await observe(outcome);
    if (mode === "abort") expect(error).toBe(stopped);
    else expect(error).toBeInstanceOf(TimeoutError);
    expect(probeSignal?.aborted).toBe(false);
  } finally {
    health.resolve(Response.json({ tier: "pro" }));
    await Promise.allSettled([first, second]);
  }
  expect((await second).map((job) => job.id)).toEqual([firstId]);
  expect(probes).toBe(1);
});

it("uses the original project for every batch and detail request", async () => {
  const projectIds: Array<string | null> = [];
  const options = { projectId: "first-project", pollIntervalMs: 1 };
  const client = new XbergClient({
    baseUrl: origin,
    target: "pro",
    sleep: async () => {
      options.projectId = "next-project";
    },
    fetch: async (input, init) => {
      const url = new URL(String(input));
      if (url.pathname === batchPath) {
        const body = JSON.parse(String(init?.body)) as { project_id: string };
        projectIds.push(body.project_id);
        return Response.json({ jobs: [{ id: firstId, status: projectIds.length === 1 ? "processing" : "completed" }] });
      }
      projectIds.push(url.searchParams.get("project_id"));
      return completeJob(firstId);
    },
  });

  expect((await client.waitForJobs([firstId], options))[0]?.id).toBe(firstId);
  expect(projectIds).toEqual(["first-project", "first-project", "first-project"]);
});

it("reads terminal metadata concurrently, with a bound and ordered results", async () => {
  const ids = Array.from({ length: 12 }, (_, index) => "11111111-1111-4111-8111-" + String(index).padStart(12, "0"));
  const overlap = Promise.withResolvers<void>();
  const complete = Promise.withResolvers<void>();
  let inFlight = 0;
  let maximum = 0;
  const client = new XbergClient({
    baseUrl: origin,
    target: "pro",
    fetch: async (input) => {
      const url = new URL(String(input));
      if (url.pathname === batchPath) return Response.json({ jobs: ids.map((id) => ({ id, status: "completed" })) });
      inFlight += 1;
      maximum = Math.max(maximum, inFlight);
      if (inFlight === 2) overlap.resolve();
      await complete.promise;
      inFlight -= 1;
      return completeJob(url.pathname.split("/").at(-1) ?? "");
    },
  });
  const waiting = client.waitForJobs(ids, { timeoutMs: 2000 });
  try {
    await observe(overlap.promise);
  } finally {
    complete.resolve();
    await Promise.allSettled([waiting]);
  }
  expect((await waiting).map((job) => job.id)).toEqual(ids);
  expect(maximum).toBe(8);
});

it("rejects a status outside the batch enum without waiting until the deadline", async () => {
  const client = new XbergClient({
    baseUrl: origin,
    target: "pro",
    fetch: async () => Response.json({ jobs: [{ id: firstId, status: "typo" }] }),
  });
  await expect(client.waitForJobs([firstId], { pollIntervalMs: 1, timeoutMs: 30 })).rejects.toBeInstanceOf(
    ValidationError,
  );
});
