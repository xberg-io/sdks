import assert from "node:assert/strict";
import test from "node:test";
import { NotFoundError } from "../dist/index.js";
import { assertDeploymentCensus, deploymentPlan, missingOperations, redact, runDeployment } from "./deployment.mjs";

const JOB = "11111111-1111-4111-8111-111111111111";

function rowsFor(plan) {
  return plan.map((entry) =>
    entry.skip ? { name: entry.name, status: "skipped", detail: entry.skip } : { name: entry.name, status: "passed" },
  );
}

test("deployment plan is seven rows and skips only Pro's IAP-guarded surface check", () => {
  for (const tier of ["pro", "enterprise"]) assert.equal(deploymentPlan(tier).length, 7);
  assert.deepEqual(
    deploymentPlan("pro").filter((entry) => entry.skip),
    [{ name: "served OpenAPI includes vendored operations", skip: "IAP" }],
  );
  assert.deepEqual(
    deploymentPlan("enterprise").filter((entry) => entry.skip),
    [],
  );
  assert.throws(() => deploymentPlan(""));
});

test("deployment census rejects missing, duplicated, failed and unplanned skipped rows", () => {
  const plan = deploymentPlan("pro");
  const valid = rowsFor(plan);
  assertDeploymentCensus(plan, valid);
  const ran = (index, row) => valid.map((value, position) => (position === index ? row : value));
  for (const rows of [
    [],
    valid.slice(0, -1),
    [...valid, valid.at(-1)],
    ran(2, { name: plan[2].name, status: "failed", detail: "AssertionError: planted" }),
    ran(2, { name: plan[2].name, status: "skipped", detail: "IAP" }),
    ran(1, { name: plan[1].name, status: "passed" }),
    ran(1, { name: plan[1].name, status: "skipped", detail: "other" }),
  ])
    assert.throws(() => assertDeploymentCensus(plan, rows));
  assert.throws(() => assertDeploymentCensus([], []));
});

test("failure detail redacts the project key", () => {
  assert.equal(
    redact("rejected sk-project-secret twice: sk-project-secret", { XBERG_API_KEY: "sk-project-secret" }),
    "rejected [credential] twice: [credential]",
  );
  assert.equal(redact("nothing to hide", {}), "nothing to hide");
});

function stubClient(overrides = {}) {
  const calls = [];
  const record =
    (name, value) =>
    (...args) => {
      calls.push([name, ...args]);
      return Promise.resolve().then(() => (typeof value === "function" ? value(...args) : value));
    };
  const contents = new Map();
  let next = 0;
  const client = {
    extract: record("extract", ({ file }) => {
      const id = `${JOB.slice(0, -1)}${next++}`;
      contents.set(id, new TextDecoder().decode(file.data));
      return { id };
    }),
    waitForJob: record("waitForJob", (id) => ({ id, status: "completed" })),
    waitForJobs: record("waitForJobs", (ids) => ids.map((id) => ({ id, status: "completed" }))),
    getJobResult: record("getJobResult", (id) => ({
      job_id: id,
      status: "completed",
      results: [{ content: contents.get(id) }],
    })),
    cancelJob: record("cancelJob", undefined),
    getJob: record("getJob", (id) => {
      if (!contents.has(id)) throw new NotFoundError("Job not found", { status: 404, body: null });
      return { id, status: "completed" };
    }),
    createSavedPreset: record("createSavedPreset", (body) => ({ success: true, id: "preset", name: body.name })),
    getSavedPreset: record("getSavedPreset", () => {
      if (calls.some(([name]) => name === "deleteSavedPreset"))
        throw new NotFoundError("Preset not found", { status: 404, body: null });
      return { name: calls.find(([name]) => name === "createSavedPreset")[1].name };
    }),
    deleteSavedPreset: record("deleteSavedPreset", undefined),
    ...overrides,
  };
  return { client, calls };
}

const healthy = (tier) => () => Promise.resolve(Response.json({ tier }));

test("Pro deployment run passes every planned check and never fetches the IAP-guarded document", async () => {
  const fetched = [];
  const { client, calls } = stubClient();
  const { plan, rows } = await runDeployment({
    client,
    tier: "pro",
    baseUrl: "https://pro.example.test",
    runId: "unit",
    fetchImpl: (url) => {
      fetched.push(url);
      return healthy("pro")();
    },
  });
  assertDeploymentCensus(plan, rows);
  assert.deepEqual(fetched, ["https://pro.example.test/healthz"]);
  assert.equal(calls.filter(([name]) => name === "extract").length, 3);
  assert.deepEqual(
    calls.filter(([name]) => name === "deleteSavedPreset"),
    [["deleteSavedPreset", "preset"]],
  );
});

test("a failing check is recorded as failed, the preset is still deleted, and the census rejects the run", async () => {
  const { client, calls } = stubClient({
    getSavedPreset: () => Promise.reject(new Error("read failed for sk-project-secret")),
  });
  process.env.XBERG_API_KEY = "sk-project-secret";
  try {
    const { plan, rows } = await runDeployment({
      client,
      tier: "pro",
      baseUrl: "https://pro.example.test",
      runId: "unit",
      fetchImpl: healthy("pro"),
    });
    const failed = rows.filter((row) => row.status === "failed");
    assert.deepEqual(failed, [
      { name: "saved preset create/get/delete", status: "failed", detail: "Error: read failed for [credential]" },
    ]);
    assert.equal(calls.filter(([name]) => name === "deleteSavedPreset").length, 1);
    assert.throws(() => assertDeploymentCensus(plan, rows));
  } finally {
    delete process.env.XBERG_API_KEY;
  }
});

test("cancelling a completed job must leave it completed", async () => {
  const { client } = stubClient({ getJob: (id) => Promise.resolve({ id, status: "cancelled" }) });
  const { rows } = await runDeployment({
    client,
    tier: "pro",
    baseUrl: "https://pro.example.test",
    runId: "unit",
    fetchImpl: healthy("pro"),
  });
  assert.equal(rows.find((row) => row.name === "terminal-cancel of a completed job").status, "failed");
});

test("a tier mismatch fails the tier row", async () => {
  const { client } = stubClient();
  const { rows } = await runDeployment({
    client,
    tier: "pro",
    baseUrl: "https://pro.example.test",
    runId: "unit",
    fetchImpl: healthy("enterprise"),
  });
  assert.equal(rows[0].status, "failed");
});

test("surface check allows only the deployment-configured paths", () => {
  const vendored = {
    "/v1/extract": { post: {} },
    "/v1/preset-suggestions": { get: {}, post: {} },
    "/v1/preset-suggestions/saved-presets/{preset_id}": { get: {} },
    "/v1/rag/lexical-jobs/{job_id}": { get: {} },
    "/v1/rag/lexical-collections/{collection_id}/documents": { post: {} },
  };
  assert.deepEqual(missingOperations(vendored, { "/v1/extract": { post: {} } }), []);
  assert.deepEqual(missingOperations(vendored, { "/v1/preset-suggestions": { get: {} } }), ["POST /v1/extract"]);
});

test("a release warns about a lagging surface and a nightly run fails on it", async () => {
  const fetchImpl = (url) =>
    Promise.resolve(Response.json(url.endsWith("/healthz") ? { tier: "enterprise" } : { paths: {} }));
  const run = async (gate) => {
    const lines = [];
    process.env.XBERG_LIVE_SURFACE_GATE = gate;
    try {
      const { rows } = await runDeployment({
        client: stubClient().client,
        tier: "enterprise",
        baseUrl: "https://enterprise.example.test",
        runId: "unit",
        fetchImpl,
        log: (line) => lines.push(line),
      });
      return { status: rows[1].status, warned: lines.some((line) => line.startsWith("::warning::")) };
    } finally {
      delete process.env.XBERG_LIVE_SURFACE_GATE;
    }
  };
  assert.deepEqual(await run("warn"), { status: "passed", warned: true });
  assert.deepEqual(await run("fail"), { status: "failed", warned: false });
});
