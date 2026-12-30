import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    children,
    ...rest
  }: {
    href: string;
    children: ReactNode;
  }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("@/lib/auth", () => ({
  isLoggedIn: () => true,
}));

vi.mock("@/lib/api", () => ({
  api: {
    resume: { list: vi.fn() },
    skillGap: { list: vi.fn() },
    dashboard: { overview: vi.fn() },
  },
}));

import DashboardPage from "@/app/dashboard/page";
import { api } from "@/lib/api";

const overview = {
  generated_at: "2026-12-30T10:00:00Z",
  counts: {
    saved_jobs: 2,
    excluded_jobs: 1,
    matches_total: 10,
    applications_total: 4,
    pending_reviews: 1,
    unread_notifications: 2,
  },
  match_classification: {
    excellent: 3,
    strong: 4,
    moderate: 1,
    low: 0,
    needs_review: 1,
    ineligible: 1,
    unclassified: 0,
  },
  applications_by_status: {
    drafted: 1,
    approved: 1,
    applied: 1,
    interview: 1,
  },
  top_opportunities: [
    {
      job_id: "job-1",
      title: "AI Engineer",
      company: "Acme",
      location: "Remote",
      url: "https://example.test/job-1",
      source: "remotive",
      work_mode: "remote",
      match_score: 70,
      suitability_score: 82,
      priority_score: 78,
      classification: "Excellent Match",
      eligibility_status: "eligible",
      main_reasons: ["8 of 10 required skills matched"],
      skill_gaps: ["Kubernetes"],
    },
  ],
  pending_review_items: [
    {
      application_id: "app-1",
      job_id: "job-1",
      job_title: "AI Engineer",
      company: "Acme",
      status: "drafted",
      updated_at: "2026-12-30T09:00:00Z",
      allowed_next_statuses: ["approved", "withdrawn"],
    },
  ],
  upcoming_deadlines: [
    {
      job_id: "job-1",
      title: "AI Engineer",
      company: "Acme",
      expires_at: "2026-12-31T10:00:00Z",
      url: "https://example.test/job-1",
    },
  ],
  upcoming_interviews: [],
  upcoming_followups: [],
  latest_discovery: {
    run_id: "run-1",
    run_date: "2026-12-30",
    trigger: "scheduled",
    status: "completed",
    started_at: "2026-12-30T01:30:00Z",
    finished_at: "2026-12-30T01:31:00Z",
    stats: { jobs_fetched: 12, jobs_inserted: 4, jobs_duplicates: 8, matches_created: 4 },
    error: null,
  },
  latest_daily_report: null,
  recent_notifications: [
    {
      notification_id: "n1",
      kind: "match",
      title: "New excellent match",
      body: "AI Engineer at Acme",
      link: "/jobs/job-1",
      severity: "info",
      is_read: false,
      created_at: "2026-12-30T01:31:00Z",
    },
  ],
  source_issues: [
    {
      source: "adzuna",
      last_error: "Rate limited",
      last_failure_at: "2026-12-30T01:30:00Z",
      error_count: 2,
    },
  ],
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.resume.list).mockResolvedValue([
    { resume_id: "r1", target_role: "AI Engineer", ats_score: 82, version: 1, created_at: null },
  ]);
  vi.mocked(api.skillGap.list).mockResolvedValue([]);
  vi.mocked(api.dashboard.overview).mockResolvedValue(overview);
});

describe("DashboardPage", () => {
  it("renders overview stats, opportunities, discovery summary and activity", async () => {
    render(<DashboardPage />);
    expect(await screen.findByText("Top opportunities")).toBeInTheDocument();
    expect(screen.getByText("New jobs today")).toBeInTheDocument();
    expect(screen.getByText("Excellent matches")).toBeInTheDocument();
    expect(screen.getByText("Awaiting review")).toBeInTheDocument();
    expect(screen.getAllByText("AI Engineer").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("Daily discovery summary")).toBeInTheDocument();
    expect(screen.getByText(/scheduled/)).toBeInTheDocument();
    expect(screen.getByText("Upcoming deadlines & interviews")).toBeInTheDocument();
    expect(screen.getByText("New excellent match")).toBeInTheDocument();
    expect(screen.getByText("Rate limited")).toBeInTheDocument();
    expect(screen.getAllByText("82/100").length).toBeGreaterThanOrEqual(1);
  });

  it("still renders legacy resume data when overview fails", async () => {
    vi.mocked(api.dashboard.overview).mockRejectedValueOnce(new Error("boom"));
    render(<DashboardPage />);
    expect((await screen.findAllByText("AI Engineer")).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("82/100").length).toBeGreaterThanOrEqual(1);
  });
});
