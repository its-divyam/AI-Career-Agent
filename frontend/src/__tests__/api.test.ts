import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";

function mockFetch(response: { ok: boolean; statusText?: string; json: unknown }) {
  const fn = vi.fn().mockResolvedValue({
    ok: response.ok,
    statusText: response.statusText ?? "",
    // Real fetch rejects json() on a non-JSON body.
    json: response.json === null
      ? vi.fn().mockRejectedValue(new SyntaxError("Unexpected end of JSON input"))
      : async () => response.json,
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("api request error mapping", () => {
  it("throws the backend's error.message on non-ok", async () => {
    mockFetch({
      ok: false,
      statusText: "Bad Request",
      json: { error: { message: "Resume has not been parsed yet" } },
    });
    await expect(api.tasks.status("t1")).rejects.toThrow(
      "Resume has not been parsed yet"
    );
  });

  it("falls back to statusText when body has no message", async () => {
    mockFetch({ ok: false, statusText: "Not Found", json: {} });
    await expect(api.tasks.status("t1")).rejects.toThrow("Not Found");
  });

  it("falls back to statusText when body is not JSON", async () => {
    mockFetch({ ok: false, statusText: "Bad Gateway", json: null });
    // json() rejects -> caught -> { error: { message: statusText } }
    await expect(api.tasks.status("t1")).rejects.toThrow("Bad Gateway");
  });

  it("sends Authorization header when token exists", async () => {
    localStorage.setItem("token", "jwt-123");
    const fetchMock = mockFetch({ ok: true, json: { task_id: "t1", status: "PENDING" } });
    await api.tasks.status("t1");
    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers.Authorization).toBe("Bearer jwt-123");
  });

  it("sends JSON content-type for object bodies", async () => {
    const fetchMock = mockFetch({ ok: true, json: {} });
    await api.auth.login("a@b.c", "secret");
    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers["Content-Type"]).toBe("application/json");
    expect(init.body).toBe(JSON.stringify({ email: "a@b.c", password: "secret" }));
  });

  it("does not set content-type for FormData (browser sets boundary)", async () => {
    const fetchMock = mockFetch({ ok: true, json: {} });
    const form = new FormData();
    form.append("file", "x");
    await api.resume.upload(new File(["x"], "r.pdf"), "AI Engineer");
    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers["Content-Type"]).toBeUndefined();
  });
});
