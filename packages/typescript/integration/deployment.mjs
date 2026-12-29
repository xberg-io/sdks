import assert from "node:assert/strict";
import { execFile } from "node:child_process";
import { randomUUID } from "node:crypto";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

// scripts/live-installed.sh points this at the package installed from npm. ~keep
const { NotFoundError, XbergClient } = await import(process.env.XBERG_SDK_MODULE || "../dist/index.js");

const WAIT = { timeoutMs: 300_000, pollIntervalMs: 500, backoff: "constant" };
const CREDENTIALS = ["XBERG_API_KEY"];
const SURFACE = "served OpenAPI includes vendored operations";
const VENDORED_API_SPEC = fileURLToPath(new URL("../../../spec/api/openapi.yaml", import.meta.url));
const METHODS = new Set(["get", "post", "put", "patch", "delete"]);
// Enterprise drops these from its served document unless the deployment configures a suggestion
// model or lexical intake respectively (services/api/src/rest/openapi.rs, deployed_openapi_spec); /healthz does not say which.
const DEPLOYMENT_CONFIGURED_PATHS = new Set([
  "/v1/preset-suggestions",
  "/v1/preset-suggestions/saved-presets/{preset_id}",
  "/v1/rag/lexical-collections/{collection_id}/documents",
  "/v1/rag/lexical-jobs/{job_id}",
]);

/** The fixed census for one tier. Pro's OpenAPI document sits behind the demo's identity-aware proxy. */
export function deploymentPlan(tier) {
  assert.ok(tier === "pro" || tier === "enterprise", `unknown tier ${JSON.stringify(tier)}`);
  return [
    { name: "live server tier" },
    { name: SURFACE, ...(tier === "pro" ? { skip: "IAP" } : {}) },
    { name: "single extraction round trip" },
    { name: "two concurrent extractions through the bulk wait" },
    { name: "terminal-cancel of a completed job" },
    { name: "missing job typed 404" },
    { name: "saved preset create/get/delete" },
  ];
}

/** Require exactly the planned rows, in order, each passed or skipped for its planned reason. */
export function assertDeploymentCensus(plan, rows) {
  assert.ok(plan.length > 0, "deployment plan must not be empty");
  assert.deepEqual(
    rows.map((row) => row.name),
    plan.map((entry) => entry.name),
    "deployment census rows differ from the plan",
  );
  for (const [index, entry] of plan.entries()) {
    const expected = entry.skip ? { status: "skipped", detail: entry.skip } : { status: "passed" };
    const { status, detail } = rows[index];
    assert.deepEqual(
      status === "skipped" ? { status, detail } : { status },
      expected,
      `census row ${entry.name} is ${status}`,
    );
  }
}

export function redact(text, environment = process.env) {
  let redacted = String(text);
  for (const name of CREDENTIALS) {
    const value = environment[name];
    if (value) redacted = redacted.split(value).join("[credential]");
  }
  return redacted;
}

async function vendoredPaths() {
  const { stdout } = await promisify(execFile)("yq", ["-o=json", ".paths", VENDORED_API_SPEC], {
    maxBuffer: 64 * 1024 * 1024,
  });
  return JSON.parse(stdout);
}

/** Vendored operations the server does not serve, except the deployment-configured ones. */
export function missingOperations(vendored, served) {
  const servedOperations = operationSet(served);
  return [...operationSet(vendored)]
    .filter((operation) => !DEPLOYMENT_CONFIGURED_PATHS.has(operation.slice(operation.indexOf(" ") + 1)))
    .filter((operation) => !servedOperations.has(operation))
    .sort();
}

function operationSet(paths) {
  return new Set(
    Object.entries(paths).flatMap(([path, item]) =>
      Object.keys(item)
        .filter((method) => METHODS.has(method))
        .map((method) => `${method.toUpperCase()} ${path}`),
    ),
  );
}

async function checkTier(baseUrl, tier, fetchImpl) {
  const response = await fetchImpl(`${baseUrl}/healthz`, { redirect: "manual" });
  assert.equal(response.status, 200, `/healthz answered ${response.status}`);
  assert.equal((await response.json()).tier, tier, "live server tier differs from the requested SDK target");
}

async function checkSurface(baseUrl, fetchImpl, log) {
  const response = await fetchImpl(`${baseUrl}/api-doc/openapi.json`, { redirect: "manual" });
  assert.equal(response.status, 200, `/api-doc/openapi.json answered ${response.status}`);
  const served = (await response.json()).paths;
  const vendored = await vendoredPaths();
  assert.ok(operationSet(vendored).size > 0, "vendored OpenAPI declares no operations");
  const missing = missingOperations(vendored, served);
  if (missing.length > 0 && process.env.XBERG_LIVE_SURFACE_GATE === "warn") {
    log(`::warning::vendored operations missing from the live server: ${JSON.stringify(missing)}`);
    return;
  }
  assert.deepEqual(missing, [], "vendored operations missing from the live server");
}

function fixture(marker) {
  return {
    name: `${marker}.txt`,
    mimeType: "text/plain",
    data: new TextEncoder().encode(`Xberg SDK deployment fixture ${marker}\n`),
  };
}

async function requireMarker(client, jobId, marker) {
  const result = await client.getJobResult(jobId);
  assert.equal(result.job_id, jobId, "result belongs to another job");
  assert.equal(result.status, "completed", `job ${jobId} ended ${result.status}`);
  assert.equal(result.results?.length, 1, "one text upload must return exactly one extracted document");
  assert.ok(result.results[0].content.includes(marker), "extracted content lost the run marker");
}

function deploymentChecks({ client, tier, baseUrl, runId, fetchImpl, log }) {
  const marker = (name) => `sdk-ci-${runId}-typescript-${name}-${randomUUID().slice(0, 12)}`;
  const submit = async (name) => {
    const value = marker(name);
    const job = await client.extract({ file: fixture(value) });
    return { id: job.id, marker: value };
  };
  const state = {};
  return [
    () => checkTier(baseUrl, tier, fetchImpl),
    () => checkSurface(baseUrl, fetchImpl, log),
    async () => {
      const job = await submit("single");
      const terminal = await client.waitForJob(job.id, WAIT);
      assert.equal(terminal.id, job.id);
      assert.equal(terminal.status, "completed");
      await requireMarker(client, job.id, job.marker);
      state.completedJob = job.id;
    },
    async () => {
      const jobs = [await submit("bulk-0"), await submit("bulk-1")];
      assert.equal(new Set(jobs.map((job) => job.id)).size, 2, "two submissions returned the same job");
      const waited = await client.waitForJobs(
        jobs.map((job) => job.id),
        WAIT,
      );
      assert.deepEqual(
        waited.map((job) => job.id),
        jobs.map((job) => job.id),
        "bulk wait lost the request order",
      );
      for (const job of jobs) await requireMarker(client, job.id, job.marker);
    },
    async () => {
      assert.ok(state.completedJob, "no completed job to cancel; the single extraction check failed");
      await client.cancelJob(state.completedJob);
      assert.equal((await client.getJob(state.completedJob)).status, "completed", "cancel changed a completed job");
    },
    async () => {
      await assert.rejects(
        client.getJob(randomUUID()),
        (error) => error instanceof NotFoundError && error.status === 404,
      );
    },
    async () => {
      const name = marker("preset");
      const created = await client.createSavedPreset({
        name,
        preferred_call_mode: "text_only",
        schema: { type: "object" },
      });
      try {
        assert.equal(created.success, true, "saved preset creation did not report success");
        assert.equal((await client.getSavedPreset(created.id)).name, name, "saved preset name did not round-trip");
      } finally {
        await client.deleteSavedPreset(created.id);
      }
      await assert.rejects(
        client.getSavedPreset(created.id),
        (error) => error instanceof NotFoundError && error.status === 404,
      );
    },
  ];
}

/** Run every planned check against a deployment and return one row per plan entry. */
export async function runDeployment({ client, tier, baseUrl, runId, fetchImpl = fetch, log = () => {} }) {
  const plan = deploymentPlan(tier);
  const rows = [];
  const operations = deploymentChecks({ client, tier, baseUrl, runId, fetchImpl, log });
  assert.equal(operations.length, plan.length, "every planned check needs exactly one operation");
  for (const [index, entry] of plan.entries()) {
    if (entry.skip) {
      rows.push({ name: entry.name, status: "skipped", detail: entry.skip });
      log(`SKIP ${entry.name}: skipped: ${entry.skip}`);
      continue;
    }
    try {
      await operations[index]();
      rows.push({ name: entry.name, status: "passed" });
      log(`PASS ${entry.name}`);
    } catch (error) {
      const detail = redact(`${error?.name ?? "Error"}: ${error?.message ?? error}`);
      rows.push({ name: entry.name, status: "failed", detail });
      log(`FAIL ${entry.name}: ${detail}`);
    }
  }
  return { plan, rows };
}

async function main() {
  const tier = process.env.XBERG_LIVE_TIER ?? "";
  const plan = deploymentPlan(tier);
  const log = (line) => process.stdout.write(`${line}\n`);
  log(`deployment census (${tier}, ${plan.length} rows): ${JSON.stringify(plan.map((entry) => entry.name))}`);
  const missing = ["XBERG_LIVE_BASE_URL", "XBERG_API_KEY"].filter((name) => !process.env[name]);
  if (missing.length > 0) {
    process.stderr.write(`${missing.join(", ")} required for the deployment profile; nothing ran\n`);
    process.exitCode = 1;
    return;
  }
  const baseUrl = process.env.XBERG_LIVE_BASE_URL.replace(/\/+$/, "");
  const client = new XbergClient({ baseUrl, apiKey: process.env.XBERG_API_KEY, target: tier });
  const runId = process.env.XBERG_LIVE_RUN_ID || randomUUID().slice(0, 12);
  const { rows } = await runDeployment({ client, tier, baseUrl, runId, log });
  const passed = rows.filter((row) => row.status === "passed").length;
  const skipped = rows.filter((row) => row.status === "skipped").length;
  log(`TypeScript deployment census: ${passed} passed, ${skipped} skipped, ${plan.length} planned`);
  assertDeploymentCensus(plan, rows);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  main().catch((error) => {
    process.stderr.write(`TypeScript deployment contracts failed: ${redact(error?.message ?? error)}\n`);
    process.exitCode = 1;
  });
}
