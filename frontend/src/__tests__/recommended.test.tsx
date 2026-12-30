import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { JobCard } from "@/lib/api";

const push = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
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

const job: JobCard = {
  job_id: "job-1",
  title: "AI Engineer",
  company: "Acme",
  location: "Remote",
  work_mode: "remote",
  employment_type: "full_time",
  salary_min: 100000,
  salary_max: 150000,
  salary_currency: "USD",
  posted_at: "2026-12-29T10:00:00Z",
  expires_at: null,
  source: "remotive",
  url: "https://example.test/job-1",
  domain: "Artificial Intelligence",
  experience_level: "entry",
  listing_status: "active",
  discovered_at: "2026-12-29T10:00:00Z",
  last_checked_at: null,
  match_score: 72,
  suitability_score: 82,
  priority_score: 78,
  classification: "Excellent Match",
  eligibility_status: "eligible",
  skill_gaps: ["Kubernetes"],
  matched_skills: ["Python", "FastAPI"],
  match_reasons: ["8 of 10 required skills matched"],
  score_breakdown: null,
  explanation: "Strong skill overlap and eligible.",
  is_saved: false,
  is_excluded: false,
  excluded_reason: null,
  application_status: null,
  application_id: null,
};

vi.mock("@/lib/api", () => ({
  api: {
    resume: { list: vi.fn() },
    jobs: {
      recommended: vi.fn(),
      state: vi.fn(),
    },
    applications: { create: vi.fn() },
  },
}));

import RecommendedJobsPage from "@/app/jobs/recommended/page";
import { api } from "@/lib/api";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.resume.list).mockResolvedValue([
    { resume_id: "r1", target_role: "AI Engineer", ats_score: 80, version: 1, created_at: null },
  ]);
  vi.mocked(api.jobs.recommended).mockResolvedValue({ jobs: [job], total: 1 });
  vi.mocked(api.jobs.state).mockResolvedValue({
    job_id: "job-1",
    is_saved: true,
    is_excluded: false,
    reason: null,
    updated_at: null,
  });
});

describe("RecommendedJobsPage", () => {
  it("renders ranked job cards with classification and scores", async () => {
    render(<RecommendedJobsPage />);
    expect(await screen.findByText("AI Engineer")).toBeInTheDocument();
    expect(screen.getByText("82%")).toBeInTheDocument();
    expect(screen.getAllByText("Excellent Match").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/1 recommended job/)).toBeInTheDocument();
    expect(screen.getByText("Kubernetes")).toBeInTheDocument();
  });

  it("sends filters and sorting to the API when applied", async () => {
    const user = userEvent.setup();
    render(<RecommendedJobsPage />);
    await screen.findByText("AI Engineer");

    await user.selectOptions(screen.getByLabelText("Classification"), "excellent");
    await user.selectOptions(screen.getByLabelText("Eligibility"), "eligible");
    await user.type(screen.getByLabelText("Minimum score"), "70");
    await user.selectOptions(screen.getByLabelText("Work mode"), "remote");
    await user.selectOptions(screen.getByLabelText("Source"), "remotive");
    await user.selectOptions(screen.getByLabelText("Sort by"), "priority");
    await user.click(screen.getByRole("button", { name: "Apply filters" }));

    await waitFor(() => {
      expect(api.jobs.recommended).toHaveBeenLastCalledWith({
        limit: 50,
        sort: "priority",
        classification: "excellent",
        eligibility: "eligible",
        min_score: 70,
        work_mode: "remote",
        source: "remotive",
      });
    });
  });

  it("saves and excludes jobs through the job-state endpoint", async () => {
    const user = userEvent.setup();
    render(<RecommendedJobsPage />);
    await screen.findByText("AI Engineer");

    await user.click(screen.getByRole("button", { name: "Save job" }));
    await waitFor(() =>
      expect(api.jobs.state).toHaveBeenCalledWith("job-1", { is_saved: true })
    );

    await user.click(screen.getByRole("button", { name: "Exclude" }));
    await waitFor(() =>
      expect(api.jobs.state).toHaveBeenCalledWith("job-1", {
        is_excluded: true,
        reason: "Excluded from recommendations",
      })
    );
  });

  it("shows an error state when recommendations fail to load", async () => {
    vi.mocked(api.jobs.recommended).mockRejectedValueOnce(
      new Error("Database unavailable")
    );
    render(<RecommendedJobsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Database unavailable"
    );
  });
});
