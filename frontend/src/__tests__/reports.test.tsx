import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("@/lib/auth", () => ({
  isLoggedIn: () => true,
}));

vi.mock("recharts", () => {
  const Null = () => null;
  return {
    ResponsiveContainer: Null,
    LineChart: Null,
    Line: Null,
    BarChart: Null,
    Bar: Null,
    PieChart: Null,
    Pie: Null,
    Cell: Null,
    XAxis: Null,
    YAxis: Null,
    Tooltip: Null,
    Legend: Null,
    CartesianGrid: Null,
  };
});

const analytics = {
  range: { days: 30, start_date: "2026-12-01", end_date: "2026-12-30" },
  jobs_discovered_over_time: [{ date: "2026-12-30", discovered: 12, unique_added: 4 }],
  applications_submitted_over_time: [{ date: "2026-12-30", submitted: 1, created: 2 }],
  matches_created_over_time: [{ date: "2026-12-30", matches: 4 }],
  match_distribution: {
    counts: { excellent: 3, strong: 2 },
    total: 5,
    eligibility: { eligible: 5 },
  },
  application_status_distribution: { counts: { applied: 1, interview: 1 }, total: 2 },
  source_performance: [
    {
      source: "remotive",
      jobs_fetched_total: 12,
      jobs_stored_total: 4,
      matches: 3,
      applications: 1,
      submitted: 1,
      error_count: 0,
    },
  ],
  domain_distribution: [
    {
      domain: "Artificial Intelligence",
      matches: 5,
      avg_match_score: 72.5,
      excellent_matches: 3,
      strong_matches: 2,
      applications: 2,
    },
  ],
  skill_gap_frequency: [{ skill: "Kubernetes", count: 4, from_matches: 4, from_analyses: 0 }],
  conversion: {},
  application_conversion: {
    applications_total: 2,
    approved_or_beyond: 2,
    submitted: 1,
    interviews: 1,
    offers: 0,
    approval_rate: { numerator: 2, denominator: 2, value: 1, percent: 100, reliable: true },
    application_to_interview_ratio: {
      numerator: 1,
      denominator: 1,
      value: 1,
      percent: 100,
      reliable: false,
    },
    interview_to_offer_ratio: {
      numerator: 0,
      denominator: 1,
      value: 0,
      percent: 0,
      reliable: false,
    },
    min_ratio_sample: 3,
    reliable: false,
  },
  interview_offer_progress: {
    submitted: 1,
    assessment: 0,
    interview: 1,
    offer: 0,
    rejected: 0,
    withdrawn: 0,
  },
  summary: { applications_total: 2, submitted_total: 1, matches_total: 5 },
};

vi.mock("@/lib/api", () => ({
  api: {
    reports: {
      latest: vi.fn(),
      generate: vi.fn(),
      dailyLatest: vi.fn(),
      dailyList: vi.fn(),
      dailyGenerate: vi.fn(),
      dailyGet: vi.fn(),
      analytics: vi.fn(),
    },
  },
}));

import ReportsPage from "@/app/reports/page";
import { api } from "@/lib/api";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.reports.latest).mockResolvedValue({
    report_id: "w1",
    week_start: "2026-12-28",
    metrics: {
      resumes: 1,
      skill_gap_analyses: 2,
      matches: 5,
      avg_match_score: 72.5,
      applications_total: 2,
      applications_by_status: { drafted: 1, approved: 1, applied: 1 },
    },
    markdown: "# Weekly Progress Report — week of 2026-12-28\n\nBody",
    created_at: "2026-12-30T10:00:00Z",
  });
  vi.mocked(api.reports.generate).mockResolvedValue({
    report_id: "w1",
    week_start: "2026-12-28",
    metrics: {},
    markdown: "# Regenerated",
    created_at: null,
  });
  vi.mocked(api.reports.dailyLatest).mockResolvedValue({
    report_id: "d1",
    report_date: "2026-12-30",
    metrics: {
      jobs_discovered: 12,
      matches_created: 4,
      applications_submitted: 1,
      pending_reviews: 1,
    },
    markdown: "# Daily Job-Hunting Report — 2026-12-30\n\nDaily body",
    created_at: "2026-12-30T15:30:00Z",
    updated_at: "2026-12-30T15:30:00Z",
  });
  vi.mocked(api.reports.dailyList).mockResolvedValue([
    {
      report_id: "d1",
      report_date: "2026-12-30",
      metrics: {},
      created_at: null,
      updated_at: null,
    },
  ]);
  vi.mocked(api.reports.dailyGenerate).mockResolvedValue({
    report_id: "d1",
    report_date: "2026-12-30",
    metrics: {},
    markdown: "# Regenerated daily",
    created_at: null,
    updated_at: null,
  });
  vi.mocked(api.reports.dailyGet).mockResolvedValue({
    report_id: "d1",
    report_date: "2026-12-30",
    metrics: {},
    markdown: "# Daily fetched",
    created_at: null,
    updated_at: null,
  });
  vi.mocked(api.reports.analytics).mockResolvedValue(analytics);
});

describe("ReportsPage", () => {
  it("renders weekly report and regenerates it", async () => {
    const user = userEvent.setup();
    render(<ReportsPage />);
    expect(await screen.findByText(/Weekly Progress Report/)).toBeInTheDocument();
    expect(screen.getByText("72.5%")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Regenerate this week" }));
    await waitFor(() => expect(api.reports.generate).toHaveBeenCalled());
    expect(await screen.findByText("# Regenerated")).toBeInTheDocument();
  });

  it("shows daily reports and generates a daily report", async () => {
    const user = userEvent.setup();
    render(<ReportsPage />);
    await screen.findByText(/Weekly Progress Report/);
    await user.click(screen.getByRole("tab", { name: "Daily Reports" }));
    expect(await screen.findByText(/Daily Job-Hunting Report/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Regenerate today" }));
    await waitFor(() => expect(api.reports.dailyGenerate).toHaveBeenCalled());
    expect(await screen.findByText("# Regenerated daily")).toBeInTheDocument();
  });

  it("renders analytics tables, conversion ratios and reloads on range change", async () => {
    const user = userEvent.setup();
    render(<ReportsPage />);
    await screen.findByText(/Weekly Progress Report/);
    await user.click(screen.getByRole("tab", { name: "Analytics" }));
    expect(await screen.findByText("Source performance")).toBeInTheDocument();
    expect(screen.getByText("Artificial Intelligence")).toBeInTheDocument();
    expect(screen.getByText("Kubernetes")).toBeInTheDocument();
    expect(screen.getByText("Approval rate")).toBeInTheDocument();
    expect(screen.getByText("100%")).toBeInTheDocument();
    expect(screen.getAllByText(/insufficient data/).length).toBeGreaterThanOrEqual(1);

    await user.selectOptions(screen.getByLabelText("Time range"), "90");
    await waitFor(() => expect(api.reports.analytics).toHaveBeenCalledWith(90));
  });

  it("surfaces generation errors", async () => {
    vi.mocked(api.reports.generate).mockRejectedValueOnce(new Error("LLM unavailable"));
    const user = userEvent.setup();
    render(<ReportsPage />);
    await screen.findByText(/Weekly Progress Report/);
    await user.click(screen.getByRole("button", { name: "Regenerate this week" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("LLM unavailable");
  });
});
