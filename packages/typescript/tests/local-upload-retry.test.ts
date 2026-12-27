import { describe, expect, it, vi } from "vitest";
import { XbergClient, XbergError, type XbergClientOptions } from "../src/index.js";

function pro(fetch: typeof globalThis.fetch, options: Partial<XbergClientOptions> = {}): XbergClient {
  return new XbergClient({ baseUrl: "https://pro.test", target: "pro", sleep: async () => {}, fetch, ...options });
}

describe("local upload retries", () => {
  const upload = (client: XbergClient): Promise<void> =>
    client.putLocalUpload("project", "one-use", new Uint8Array([1, 2]));

  it.each([
    [502, false],
    [503, false],
    [504, false],
    [502, true],
    [503, true],
    [504, true],
  ])("sends the one-use token once on %i when retryNonIdempotent is %s", async (status, retryNonIdempotent) => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () => Response.json({ error: "late" }, { status }));
    await expect(upload(pro(fetch, { retries: 3, retryNonIdempotent }))).rejects.toMatchObject({ status });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it.each([false, true])("sends it once after a lost response when retryNonIdempotent is %s", async (opted) => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () => {
      throw new TypeError("fetch failed", { cause: { code: "UND_ERR_SOCKET" } });
    });
    await expect(upload(pro(fetch, { retries: 3, retryNonIdempotent: opted }))).rejects.toBeInstanceOf(XbergError);
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("retries a connection that was never made, and a 429", async () => {
    const fetch = vi
      .fn<typeof globalThis.fetch>()
      .mockRejectedValueOnce(new TypeError("fetch failed", { cause: { code: "ECONNREFUSED" } }))
      .mockResolvedValueOnce(Response.json({ error: "slow down" }, { status: 429 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    await upload(pro(fetch, { retries: 3 }));
    expect(fetch).toHaveBeenCalledTimes(3);
    for (const [, init] of fetch.mock.calls) expect(init?.body).toEqual(new Uint8Array([1, 2]));
  });
});
