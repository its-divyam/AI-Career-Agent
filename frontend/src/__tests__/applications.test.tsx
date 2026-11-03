import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

// The applications page uses next/navigation hooks; stub the ones it needs.
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("@/lib/auth", () => ({
  isLoggedIn: () => true,
}));

vi.mock("@/lib/api", () => ({
  api: {
    applications: {
      list: vi.fn().mockResolvedValue([
        {
          application_id: "app-1",
          status: "drafted",
          draft_resume: null,
          draft_cover_letter: null,
          job_id: "job-1",
          job_title: "AI Engineer",
          company: "Acme",
          created_at: null,
        },
        {
          application_id: "app-2",
          status: "applied",
          draft_resume: null,
          draft_cover_letter: null,
          job_id: "job-2",
          job_title: "Data Scientist",
          company: "Beta",
          created_at: null,
        },
        {
          application_id: "app-3",
          status: "withdrawn",
          draft_resume: null,
          draft_cover_letter: null,
          job_id: "job-3",
          job_title: "ML Engineer",
          company: "Gamma",
          created_at: null,
        },
      ]),
      update: vi.fn().mockResolvedValue({}),
      create: vi.fn().mockResolvedValue({}),
      draft: vi.fn(),
    },
    tasks: {
      status: vi.fn(),
    },
    matches: { list: vi.fn(), run: vi.fn() },
    jobs: { list: vi.fn() },
  },
}));

import ApplicationsPage from "@/app/applications/page";

describe("applications status badges", () => {
  it("renders each application with its status badge", async () => {
    render(<ApplicationsPage />);
    expect(await screen.findByText("AI Engineer")).toBeInTheDocument();
    expect(screen.getByText("drafted")).toBeInTheDocument();
    expect(screen.getByText("applied")).toBeInTheDocument();
    expect(screen.getByText("withdrawn")).toBeInTheDocument();
  });

  it("drafted row offers Approve; applied row does not", async () => {
    render(<ApplicationsPage />);
    expect(await screen.findByText("AI Engineer")).toBeInTheDocument();
    // Approve button only on the drafted application.
    const approveButtons = screen.getAllByRole("button", { name: "Approve" });
    expect(approveButtons).toHaveLength(1);
    // Withdraw shows for drafted (and approved); applied/withdrawn rows have none.
    expect(screen.getAllByRole("button", { name: "Withdraw" })).toHaveLength(1);
  });

  it("approve calls update with the new status", async () => {
    const { api } = await import("@/lib/api");
    const user = userEvent.setup();
    render(<ApplicationsPage />);
    expect(await screen.findByText("AI Engineer")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(api.applications.update).toHaveBeenCalledWith("app-1", { status: "approved" });
  });
});
