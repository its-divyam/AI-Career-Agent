import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/lib/api";

function jsonResponse(json: unknown) {
  return {
    ok: true,
    statusText: "OK",
    json: async () => json,
    headers: { get: () => null },
  };
}

function mockFetch(json: unknown = {}) {
  const fn = vi.fn().mockResolvedValue(jsonResponse(json));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("automation API client", () => {
  it("runs discovery and lists runs with auth", async () => {
    localStorage.setItem("token", "t");
    const fetchMock = mockFetch({ status: "completed" });
    await api.discovery.run();
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/discovery/run");
    expect(init.method).toBe("POST");
    expect(init.headers.Authorization).toBe("Bearer t");

    mockFetch([]);
    await api.discovery.runs(5);
    expect(vi.mocked(fetch).mock.calls[0][0]).toBe("/api/v1/discovery/runs?limit=5");
  });

  it("builds recommended job query parameters and omits empty values", async () => {
    const fetchMock = mockFetch({ jobs: [], total: 0 });
    await api.jobs.recommended({
      classification: "excellent",
      min_score: 65,
      sort: "priority",
      saved: true,
      work_mode: "",
    });
    const url = fetchMock.mock.calls[0][0] as string;
    expect(url).toContain("/api/v1/jobs/recommended?");
    expect(url).toContain("classification=excellent");
    expect(url).toContain("min_score=65");
    expect(url).toContain("sort=priority");
    expect(url).toContain("saved=true");
    expect(url).not.toContain("work_mode");
  });

  it("updates preferences with PATCH and resets", async () => {
    const fetchMock = mockFetch({ preference_id: "p1" });
    await api.preferences.update({ preferred_titles: ["AI Engineer"] });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/v1/preferences");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body)).toEqual({ preferred_titles: ["AI Engineer"] });

    mockFetch({ preference_id: "p1" });
    await api.preferences.reset();
    expect(vi.mocked(fetch).mock.calls[0][1]?.method).toBe("POST");
  });

  it("sends job state patches and import payloads", async () => {
    const fetchMock = mockFetch({ job_id: "j1", is_saved: true });
    await api.jobs.state("j1", { is_saved: true });
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/jobs/j1/state");
    expect(fetchMock.mock.calls[0][1].method).toBe("PATCH");

    const importMock = mockFetch({ job_id: "j2", status: "inserted" });
    await api.jobs.importJob({ source: "linkedin", url: "https://x.test/job" });
    expect(importMock.mock.calls[0][0]).toBe("/api/v1/jobs/import");
    expect(JSON.parse(importMock.mock.calls[0][1].body).source).toBe("linkedin");
  });

  it("loads application review, answers and variants", async () => {
    const fetchMock = mockFetch({ application_id: "a1" });
    await api.applications.review("a1");
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/applications/a1/review");

    const answerMock = mockFetch({ question_key: "why_role" });
    await api.applications.updateAnswer("a1", "why_role", "My answer");
    const [url, init] = answerMock.mock.calls[0];
    expect(url).toBe("/api/v1/applications/a1/answers/why_role");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(init.body)).toEqual({ edited_answer: "My answer" });

    const variantMock = mockFetch({ variant_id: "v1" });
    await api.applications.updateVariant("a1", "v1", "approved");
    expect(variantMock.mock.calls[0][0]).toBe(
      "/api/v1/applications/a1/variants/v1"
    );
    expect(JSON.parse(variantMock.mock.calls[0][1].body)).toEqual({
      approval_status: "approved",
    });
  });

  it("downloads documents as blobs and triggers a browser download", async () => {
    const blob = new Blob(["pdf"], { type: "application/pdf" });
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      statusText: "OK",
      blob: async () => blob,
      headers: {
        get: (name: string) =>
          name.toLowerCase() === "content-disposition"
            ? 'attachment; filename="resume_a1.pdf"'
            : null,
      },
    });
    vi.stubGlobal("fetch", fetchMock);
    const createObjectURL = vi.fn().mockReturnValue("blob:test");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", { createObjectURL, revokeObjectURL });
    const click = vi.fn();
    const anchor = {
      href: "",
      download: "",
      rel: "",
      click,
      remove: vi.fn(),
    };
    const appendChild = vi
      .spyOn(document.body, "appendChild")
      .mockImplementation((node) => node);
    const createElement = vi
      .spyOn(document, "createElement")
      .mockReturnValue(anchor as unknown as HTMLElement);

    const result = await api.applications.downloadDocument("a1", "resume", "pdf");
    expect(result).toBe(blob);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/v1/applications/a1/documents/resume?format=pdf"
    );
    expect(createObjectURL).toHaveBeenCalledWith(blob);
    expect(anchor.download).toBe("resume_a1.pdf");
    expect(click).toHaveBeenCalled();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:test");

    createElement.mockRestore();
    appendChild.mockRestore();
  });

  it("loads daily reports and analytics", async () => {
    const fetchMock = mockFetch({ report_date: "2026-12-30" });
    await api.reports.dailyGenerate("2026-12-30");
    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/v1/reports/daily/generate?report_date=2026-12-30"
    );
    expect(fetchMock.mock.calls[0][1].method).toBe("POST");

    const analyticsMock = mockFetch({ summary: {} });
    await api.reports.analytics(90);
    expect(analyticsMock.mock.calls[0][0]).toBe(
      "/api/v1/reports/analytics?days=90"
    );
  });

  it("toggles sources and marks notifications read", async () => {
    const fetchMock = mockFetch({ source: "remotive", enabled: true });
    await api.sources.toggle("remotive", true);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/v1/sources/remotive");
    expect(fetchMock.mock.calls[0][1].method).toBe("PATCH");

    const notifMock = mockFetch({ notification_id: "n1" });
    await api.notifications.markRead("n1");
    expect(notifMock.mock.calls[0][0]).toBe("/api/v1/notifications/n1/read");
    expect(notifMock.mock.calls[0][1].method).toBe("PATCH");
  });

  it("surfaces FastAPI detail messages on errors", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: false,
        statusText: "Bad Request",
        json: async () => ({ detail: "salary_min cannot be greater than salary_max" }),
      })
    );
    await expect(api.preferences.update({ salary_min: 10 })).rejects.toThrow(
      "salary_min cannot be greater than salary_max"
    );
  });
});
