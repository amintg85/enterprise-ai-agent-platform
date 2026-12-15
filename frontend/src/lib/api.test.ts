import { describe, expect, it, vi } from "vitest";
import { api, ApiError, tokenStore } from "./api";

function mockFetch(status: number, body: unknown) {
  return vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(body === undefined ? null : JSON.stringify(body), { status, statusText: "x" }));
}

describe("api client", () => {
  it("sends the bearer token and JSON body", async () => {
    tokenStore.set("abc");
    const spy = mockFetch(200, { ok: true });
    await api("/agents", { method: "POST", json: { name: "A" } });
    const [url, init] = spy.mock.calls[0];
    expect(url).toBe("/api/agents");
    const headers = new Headers(init!.headers);
    expect(headers.get("Authorization")).toBe("Bearer abc");
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(init!.body).toBe('{"name":"A"}');
  });

  it("surfaces validation issues from 422 responses", async () => {
    mockFetch(422, { detail: { message: "Workflow is not runnable", issues: ["Needs a trigger"] } });
    const err = (await api("/runs", { method: "POST" }).catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(422);
    expect(err.message).toBe("Workflow is not runnable");
    expect(err.issues).toEqual(["Needs a trigger"]);
  });

  it("clears the session on 401 and notifies the app", async () => {
    tokenStore.set("expired");
    const listener = vi.fn();
    window.addEventListener("relayops:unauthorized", listener);
    mockFetch(401, { detail: "Not authenticated" });
    await expect(api("/auth/me")).rejects.toThrow("Not authenticated");
    expect(tokenStore.get()).toBeNull();
    expect(listener).toHaveBeenCalledOnce();
  });

  it("reports network failures clearly", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(new TypeError("Failed to fetch"));
    await expect(api("/health")).rejects.toThrow("Cannot reach the RelayOps API");
  });

  it("returns undefined for 204 responses", async () => {
    mockFetch(204, undefined);
    await expect(api("/agents/1", { method: "DELETE" })).resolves.toBeUndefined();
  });
});
