import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

const push = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
}));

vi.mock("@/lib/auth", () => ({
  isLoggedIn: () => true,
}));

vi.mock("@/lib/api", () => ({
  api: {
    portals: {
      list: vi.fn(),
      connect: vi.fn(),
      disconnect: vi.fn(),
      refresh: vi.fn(),
    },
  },
}));

import PortalsPage from "@/app/portals/page";
import { api, type PortalConnection } from "@/lib/api";

const portals: PortalConnection[] = [
  {
    provider: "linkedin",
    label: "LinkedIn",
    capabilities: {
      authenticate: true,
      job_retrieval: false,
      saved_jobs_sync: false,
      applications_sync: false,
    },
    approval_requirement: "Job data access requires an approved Talent Solutions partner agreement.",
    status: "connected_no_job_access",
    connected: true,
    sync_note: "Connected for identity only",
    last_sync_at: null,
    last_error: null,
  },
  {
    provider: "naukri",
    label: "Naukri",
    capabilities: { authenticate: false, job_retrieval: false },
    approval_requirement: "Naukri has no public candidate-side API.",
    status: "pending_authorization",
    connected: false,
  },
];

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.portals.list).mockResolvedValue({ portals, catalog: [] });
});

describe("PortalsPage", () => {
  it("shows honest connection statuses and capabilities", async () => {
    render(<PortalsPage />);
    expect(await screen.findByTestId("portal-linkedin")).toBeInTheDocument();
    expect(screen.getByText("Connected — identity only")).toBeInTheDocument();
    expect(screen.getByText("Pending provider approval")).toBeInTheDocument();
    // capability badges are explicit about what a connection grants
    expect(
      screen.getByTestId("capability-linkedin-job_retrieval").textContent
    ).toContain("✕");
    expect(
      screen.getByTestId("capability-linkedin-authenticate").textContent
    ).toContain("✓");
    // no-job-access explanation is surfaced, never hidden
    expect(
      screen.getByText(/does not grant job-search or saved-job data/i)
    ).toBeInTheDocument();
  });

  it("disconnects a connected portal", async () => {
    const user = userEvent.setup();
    vi.mocked(api.portals.disconnect).mockResolvedValue({
      provider: "linkedin",
      status: "disconnected",
      connected: false,
    });
    render(<PortalsPage />);
    await screen.findByTestId("portal-linkedin");
    await user.click(screen.getByRole("button", { name: /disconnect/i }));
    await waitFor(() =>
      expect(api.portals.disconnect).toHaveBeenCalledWith("linkedin")
    );
  });

  it("shows an empty state when no providers are configured", async () => {
    vi.mocked(api.portals.list).mockResolvedValue({ portals: [], catalog: [] });
    render(<PortalsPage />);
    expect(
      await screen.findByText("No portal integrations configured")
    ).toBeInTheDocument();
  });
});
