import { describe, expect, it, vi } from "vitest";
import { XbergClient } from "../src/client.js";
import { ValidationError } from "../src/errors.js";

const projectId = "aaaaaaaa-1111-1111-1111-aaaaaaaaaaaa";
const dataOrigin = "https://data.fixture.test";
const controlOrigin = "https://control.fixture.test";

function clientWithFetch(
  fetchImpl: typeof fetch,
  target: "enterprise" | "pro" = "enterprise",
  headers: Record<string, string> = {},
): XbergClient {
  return new XbergClient({
    apiKey: "fixture-data-key",
    baseUrl: dataOrigin,
    controlPlaneBaseUrl: controlOrigin,
    controlPlaneToken: "fixture-control-token",
    headers: {
      Cookie: "fixture-cookie=old",
      "X-API-Key": "old-key",
      "x-project-id": "33333333-3333-4333-8333-333333333333",
      ...headers,
    },
    target,
    fetch: fetchImpl,
  });
}

describe("Product 0.8.10 routes", () => {
  it.each(["enterprise", "pro"] as const)("reads redaction capabilities on %s", async (tier) => {
    const fetchImpl = vi.fn(async (input, init) => {
      expect(String(input)).toBe(dataOrigin + "/v1/enrich/redact");
      expect(init.method).toBe("GET");
      const headers = new Headers(init.headers);
      expect(headers.get("Authorization")).toBe("Bearer fixture-session");
      expect(headers.get("X-Project-ID")).toBe(projectId);
      expect(headers.has("Cookie")).toBe(false);
      expect(headers.has("X-API-Key")).toBe(false);
      expect(init.credentials).toBe("omit");
      expect(init.redirect).toBe("manual");
      return Response.json({ available: true });
    });
    const capability = await clientWithFetch(fetchImpl, tier).getTextRedactionCapabilities(
      "fixture-session",
      projectId,
    );
    expect(capability).toEqual({ available: true });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  const redactionModes = [
    { tier: "enterprise", sessionToken: undefined },
    { tier: "enterprise", sessionToken: "fixture-session" },
    { tier: "pro", sessionToken: undefined },
    { tier: "pro", sessionToken: "fixture-session" },
  ] as const;

  it.each(redactionModes)("serializes $tier redaction for session $sessionToken", async ({ tier, sessionToken }) => {
    const input = { text: "Synthetic text", categories: ["email" as const], strategy: "mask" as const };
    const fetchImpl = vi.fn(async (url, init) => {
      expect(String(url)).toBe(dataOrigin + "/v1/enrich/redact");
      expect(init.method).toBe("POST");
      expect(init.credentials).toBe("omit");
      expect(init.redirect).toBe("manual");
      expect(JSON.parse(init.body)).toEqual(input);
      const headers = new Headers(init.headers);
      expect(headers.get("Authorization")).toBe(`Bearer ${sessionToken ?? "fixture-data-key"}`);
      expect(headers.has("Cookie")).toBe(false);
      expect(headers.get("X-Project-ID")).toBe(projectId);
      expect(headers.get("X-Xberg-Redaction-Mode")).toBe(sessionToken === undefined ? null : "signed-session");
      return Response.json({ text: "Synthetic text", counts: { total: 0 } });
    });
    const defaultHeaders = sessionToken === undefined ? {} : { "x-xberg-redaction-mode": "inherited-mode" };
    const result = await clientWithFetch(fetchImpl, tier, defaultHeaders).redactText(input, {
      projectId,
      ...(sessionToken === undefined ? {} : { sessionToken }),
    });
    expect(result).toEqual({ text: "Synthetic text", counts: { total: 0 } });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("routes rebinding to the control origin with the explicit human bearer and body selector", async () => {
    const fetchImpl = vi.fn(async (url, init) => {
      expect(String(url)).toBe(controlOrigin + "/auth/session/project");
      expect(init.method).toBe("POST");
      expect(JSON.parse(init.body)).toEqual({ project_id: projectId });
      const headers = new Headers(init.headers);
      expect(headers.get("Authorization")).toBe("Bearer fixture-session");
      expect(headers.has("X-Project-ID")).toBe(false);
      expect(headers.has("Cookie")).toBe(false);
      expect(headers.has("X-API-Key")).toBe(false);
      return Response.json({ token: "replacement", expires_at: 300 });
    });
    const response = await clientWithFetch(fetchImpl).rebindSessionProject(
      { project_id: projectId },
      "fixture-session",
    );
    expect(response).toEqual({ token: "replacement", expires_at: 300 });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("reads the rendered page inventory on the Enterprise data origin", async () => {
    const fetchImpl = vi.fn(async (url, init) => {
      expect(String(url)).toBe(dataOrigin + "/v1/jobs/job-1/pages?project_id=" + projectId);
      expect(init.method).toBe("GET");
      expect(new Headers(init.headers).has("X-Project-ID")).toBe(false);
      return Response.json({ pages: [1, 3] });
    });
    await expect(clientWithFetch(fetchImpl).getJobPageInventory("job-1", { projectId })).resolves.toEqual({
      pages: [1, 3],
    });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("uses a signed Pro session for classification capability", async () => {
    const fetchImpl = vi.fn(async (url, init) => {
      expect(String(url)).toBe(dataOrigin + "/v1/enrich/classification-capabilities");
      expect(init.method).toBe("GET");
      const headers = new Headers(init.headers);
      expect(headers.get("Authorization")).toBe("Bearer fixture-session");
      expect(headers.get("X-Project-ID")).toBe(projectId);
      expect(headers.has("Cookie")).toBe(false);
      expect(headers.has("X-API-Key")).toBe(false);
      expect(init.credentials).toBe("omit");
      expect(init.redirect).toBe("manual");
      return Response.json({ providers: ["ollama"] });
    });
    const pro = clientWithFetch(fetchImpl, "pro");
    await expect(pro.getClassificationCapabilities("fixture-session", projectId)).resolves.toEqual({
      providers: ["ollama"],
    });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("reserves, submits and reads the exact signed Pro registration receipt", async () => {
    const attemptId = "22222222-2222-4222-8222-222222222222";
    const receipt = {
      attempt_id: attemptId,
      job_id: "44444444-4444-4444-8444-444444444444",
      expires_at: "2026-12-09T15:00:00Z",
      status: "pending",
    };
    const accepted = { ...receipt, status: "accepted" };
    const fetchImpl = vi.fn(async (_url, init) => {
      const headers = new Headers(init.headers);
      expect(headers.get("Authorization")).toBe("Bearer fixture-session");
      expect(headers.get("X-Project-ID")).toBe(projectId);
      expect(headers.has("Cookie")).toBe(false);
      expect(headers.has("X-API-Key")).toBe(false);
      expect(init.redirect).toBe("manual");
      if (headers.has("X-Xberg-Registration-Attempt")) {
        expect(headers.get("X-Xberg-Registration-Attempt")).toBe(attemptId);
        return Response.json({ job_id: receipt.job_id, status: "queued" });
      }
      expect(init.body).toBeUndefined();
      return init.method === "GET" ? Response.json(accepted) : Response.json(receipt, { status: 201 });
    });
    const pro = clientWithFetch(fetchImpl, "pro");
    await expect(pro.reserveRegisteredExtractionAttempt("fixture-session", projectId)).resolves.toEqual(receipt);
    await expect(
      pro.registerExtractionDocument(
        { data: "Zml4dHVyZQ==", mime_type: "text/plain", filename: "fixture.txt" },
        { registrationAttemptId: attemptId, sessionToken: "fixture-session", projectId },
      ),
    ).resolves.toMatchObject({ job_id: receipt.job_id });
    await expect(pro.getRegisteredExtractionAttempt(attemptId, "fixture-session", projectId)).resolves.toEqual(
      accepted,
    );
    expect(fetchImpl.mock.calls.map(([url, { method }]) => [String(url), method])).toEqual([
      [dataOrigin + "/v1/extract/registered/attempts", "POST"],
      [dataOrigin + "/v1/extract/registered", "POST"],
      [dataOrigin + "/v1/extract/registered/attempts/" + attemptId, "GET"],
    ]);
  });

  it.each(["transport", "gateway"] as const)(
    "does not replay a Pro reservation after a %s failure",
    async (failure) => {
      const fetchImpl = vi.fn(async () => {
        if (failure === "transport") throw new Error("response lost");
        return Response.json({ error: "gateway_timeout" }, { status: 504 });
      });
      const pro = new XbergClient({
        baseUrl: dataOrigin,
        target: "pro",
        retries: 2,
        retryNonIdempotent: true,
        fetch: fetchImpl,
      });
      await expect(pro.reserveRegisteredExtractionAttempt("fixture-session")).rejects.toThrow();
      expect(fetchImpl).toHaveBeenCalledTimes(1);
    },
  );

  it("keeps Pro registration selectors local to the individual request", async () => {
    const attemptId = "22222222-2222-4222-8222-222222222222";
    const fetchImpl = vi.fn(async (_url, init) =>
      Response.json({
        attempt_id: attemptId,
        job_id: "44444444-4444-4444-8444-444444444444",
        expires_at: "2026-12-09T15:00:00Z",
        status: "pending",
        project: new Headers(init.headers).get("X-Project-ID"),
        attempt: new Headers(init.headers).get("X-Xberg-Registration-Attempt"),
      }),
    );
    const pro = clientWithFetch(fetchImpl, "pro", { "x-xberg-registration-attempt": projectId });
    const body = { data: "Zml4dHVyZQ==", mime_type: "text/plain", filename: "fixture.txt" };
    await expect(pro.reserveRegisteredExtractionAttempt("fixture-session")).resolves.toMatchObject({
      project: null,
      attempt: null,
    });
    await expect(pro.getRegisteredExtractionAttempt(attemptId, "fixture-session")).resolves.toMatchObject({
      project: null,
      attempt: null,
    });
    await expect(
      pro.registerExtractionDocument(body, {
        registrationAttemptId: attemptId,
        sessionToken: "fixture-session",
      }),
    ).resolves.toMatchObject({ project: null, attempt: attemptId });
    await expect(pro.registerExtractionDocument(body)).resolves.toMatchObject({
      project: "33333333-3333-4333-8333-333333333333",
      attempt: null,
    });
  });

  it("rejects a receipt that identifies a different attempt", async () => {
    const fetchImpl = vi.fn(async () =>
      Response.json({
        attempt_id: "33333333-3333-4333-8333-333333333333",
        job_id: "44444444-4444-4444-8444-444444444444",
        expires_at: "2026-12-09T15:00:00Z",
        status: "accepted",
      }),
    );
    const pro = clientWithFetch(fetchImpl, "pro");
    await expect(
      pro.getRegisteredExtractionAttempt("22222222-2222-4222-8222-222222222222", "fixture-session"),
    ).rejects.toThrow("mismatched registration receipt");
  });

  it.each([
    ["missing job ID", { job_id: undefined }],
    ["nil job ID", { job_id: "00000000-0000-0000-0000-000000000000" }],
    ["missing expiry", { expires_at: undefined }],
    ["invalid expiry", { expires_at: "not a timestamp" }],
  ])("rejects an accepted registration receipt with %s", async (_description, fields) => {
    const attemptId = "22222222-2222-4222-8222-222222222222";
    const fetchImpl = vi.fn(async () =>
      Response.json({
        attempt_id: attemptId,
        job_id: "44444444-4444-4444-8444-444444444444",
        expires_at: "2026-12-09T15:00:00Z",
        status: "accepted",
        ...fields,
      }),
    );
    const pro = clientWithFetch(fetchImpl, "pro");
    await expect(pro.getRegisteredExtractionAttempt(attemptId, "fixture-session")).rejects.toThrow(
      "invalid or mismatched registration receipt",
    );
  });

  it("refuses blank sessions and Enterprise classification capability before any request", async () => {
    const fetchImpl = vi.fn();
    const enterprise = clientWithFetch(fetchImpl);
    const pro = clientWithFetch(fetchImpl, "pro");
    await expect(enterprise.getTextRedactionCapabilities(" ")).rejects.toBeInstanceOf(ValidationError);
    await expect(pro.getClassificationCapabilities(" ")).rejects.toBeInstanceOf(ValidationError);
    await expect(enterprise.getClassificationCapabilities("fixture-session")).rejects.toThrow(
      "requires the 'pro' tier",
    );
    expect(fetchImpl).not.toHaveBeenCalled();
  });
});
