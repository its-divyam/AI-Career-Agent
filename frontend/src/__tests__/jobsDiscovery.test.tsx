import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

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
    jobs: {
      list: vi.fn(),
      searchExternal: vi.fn(),
      importExternal: vi.fn(),
      importJob: vi.fn(),
      importEmail: vi.fn(),
      importCsv: vi.fn(),
      importEmailFile: vi.fn(),
    },
    resume: { list: vi.fn() },
    matches: { list: vi.fn(), run: vi.fn() },
    applications: { create: vi.fn() },
    discovery: { latest: vi.fn(), run: vi.fn() },
  },
}));

import JobsPage from "@/app/jobs/page";
import { ToastProvider } from "@/components/ui/Toast";
import { api } from "@/lib/api";

const latestRun = {
  run_id: "run-1",
  run_key: "scheduled:2026-12-30:u1",
  run_date: "2026-12-30",
  trigger: "scheduled",
  status: "completed",
  started_at: "2026-12-30T01:30:00Z",
  finished_at: "2026-12-30T01:31:00Z",
  stats: { jobs_fetched: 12, jobs_inserted: 4, jobs_duplicates: 8, matches_created: 4 },
  error: null,
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.jobs.list).mockResolvedValue([
    {
      job_id: "j1",
      source: "manual",
      title: "AI Engineer",
      company: "Acme",
      location: "Remote",
    },
  ]);
  vi.mocked(api.resume.list).mockResolvedValue([
    { resume_id: "r1", target_role: "AI Engineer", ats_score: 82, version: 1, created_at: null },
  ]);
  vi.mocked(api.matches.list).mockResolvedValue([]);
  vi.mocked(api.discovery.latest).mockResolvedValue(latestRun);
  vi.mocked(api.discovery.run).mockResolvedValue({
    status: "completed",
    stats: { jobs_inserted: 2, matches_created: 3 },
  });
});

describe("JobsPage discovery and imports", () => {
  it("shows the latest discovery run and triggers a manual run", async () => {
    const user = userEvent.setup();
    render(
      <ToastProvider>
        <JobsPage />
      </ToastProvider>
    );
    expect(await screen.findByText(/scheduled/)).toBeInTheDocument();
    expect(screen.getByText("Daily job discovery")).toBeInTheDocument();
    expect(screen.getByText("Import jobs (manual, CSV, email)")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Run discovery now" }));
    await waitFor(() => expect(api.discovery.run).toHaveBeenCalled());
    expect(await screen.findByText(/Discovery finished: 2 new jobs, 3 matches/)).toBeInTheDocument();
  });

  it("shows an error alert when discovery fails", async () => {
    vi.mocked(api.discovery.run).mockRejectedValueOnce(
      new Error("Upload and parse a resume before running job discovery")
    );
    const user = userEvent.setup();
    render(<JobsPage />);
    await screen.findByText("Daily job discovery");
    await user.click(screen.getByRole("button", { name: "Run discovery now" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Upload and parse a resume before running job discovery"
    );
  });
});
