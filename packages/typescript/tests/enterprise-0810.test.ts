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

describe("Enterprise 0.8.10 routes", () => {
  it("uses the supplied signed bearer and exact project for redaction capabilities", async () => {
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
    const capability = await clientWithFetch(fetchImpl).getTextRedactionCapabilities("fixture-session", projectId);
    expect(capability).toEqual({ available: true });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it.each([undefined, "fixture-session"])("serializes redaction input for session %s", async (sessionToken) => {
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
    const result = await clientWithFetch(fetchImpl, "enterprise", defaultHeaders).redactText(input, {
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

  it("refuses a blank session and explicitly unsupported Pro tier before any request", async () => {
    const fetchImpl = vi.fn();
    const enterprise = clientWithFetch(fetchImpl);
    const pro = clientWithFetch(fetchImpl, "pro");
    await expect(enterprise.getTextRedactionCapabilities(" ")).rejects.toBeInstanceOf(ValidationError);
    await expect(pro.redactText({ text: "synthetic" })).rejects.toThrow("requires the 'enterprise' tier");
    expect(fetchImpl).not.toHaveBeenCalled();
  });
});
