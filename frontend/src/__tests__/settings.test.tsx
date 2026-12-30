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

const sourcesPayload = {
  sources: [
    {
      name: "remotive",
      label: "Remotive",
      kind: "api",
      description: "Free public API",
      homepage: "https://remotive.com",
      docs_url: null,
      requires_credentials: false,
      configured: true,
      available: true,
      supports_auto_fetch: true,
      limitations: "",
      status: "supported",
      reason: "Free public API",
      alternative: null,
      enabled: true,
    },
    {
      name: "adzuna",
      label: "Adzuna",
      kind: "api",
      description: "Official API",
      homepage: "https://developer.adzuna.com",
      docs_url: null,
      requires_credentials: true,
      configured: false,
      available: false,
      supports_auto_fetch: true,
      limitations: "",
      status: "needs_configuration",
      reason: "Official API requiring ADZUNA_APP_ID and ADZUNA_APP_KEY.",
      alternative: "Set Adzuna credentials in the backend environment to enable it.",
      enabled: false,
    },
    {
      name: "email",
      label: "Job-alert email import",
      kind: "email",
      description: "Paste job-alert email text",
      homepage: null,
      docs_url: null,
      requires_credentials: false,
      configured: true,
      available: true,
      supports_auto_fetch: false,
      limitations: "No mailbox OAuth",
      status: "supported",
      reason: "User-pasted email text",
      alternative: null,
      enabled: false,
    },
    {
      name: "linkedin",
      label: "LinkedIn",
      kind: "unsupported",
      description: "No free public API",
      homepage: "https://www.linkedin.com/jobs",
      docs_url: null,
      requires_credentials: false,
      configured: false,
      available: false,
      supports_auto_fetch: false,
      limitations: "No free public API",
      status: "unsupported",
      reason: "No free public job-search API.",
      alternative: "Copy the job URL/description into Manual import.",
      enabled: false,
    },
  ],
  enabled_sources: ["remotive"],
  fetchable_sources: ["remotive", "arbeitnow", "remoteok", "adzuna"],
  unsupported_platforms: ["linkedin"],
};

const notificationsPayload = {
  notifications: [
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
  total: 1,
  unread_count: 1,
  limit: 50,
  offset: 0,
};

vi.mock("@/lib/api", () => ({
  api: {
    sources: { list: vi.fn(), toggle: vi.fn() },
    notifications: {
      list: vi.fn(),
      markRead: vi.fn(),
      markAllRead: vi.fn(),
    },
    auth: { deleteAccount: vi.fn() },
  },
}));

import SettingsPage from "@/app/settings/page";
import { api } from "@/lib/api";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.sources.list).mockResolvedValue(sourcesPayload);
  vi.mocked(api.sources.toggle).mockResolvedValue({
    source: "remotive",
    enabled: false,
    enabled_sources: [],
  });
  vi.mocked(api.notifications.list).mockResolvedValue(notificationsPayload);
  vi.mocked(api.notifications.markRead).mockResolvedValue({
    ...notificationsPayload.notifications[0],
    is_read: true,
  });
  vi.mocked(api.notifications.markAllRead).mockResolvedValue({
    marked_read: 1,
    unread_count: 0,
  });
});

describe("SettingsPage", () => {
  it("shows source health, credential requirements and unsupported alternatives", async () => {
    render(<SettingsPage />);
    expect(await screen.findByText("Remotive")).toBeInTheDocument();
    expect(screen.getByText("Adzuna")).toBeInTheDocument();
    expect(screen.getByText("needs API keys")).toBeInTheDocument();
    expect(screen.getByText("Set credentials in backend env")).toBeInTheDocument();
    expect(screen.getByText("LinkedIn")).toBeInTheDocument();
    expect(screen.getByText(/Alternative: Copy the job URL/)).toBeInTheDocument();
    expect(screen.getByText("Job-alert email import")).toBeInTheDocument();
  });

  it("toggles fetchable sources", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await screen.findByText("Remotive");
    await user.click(screen.getByRole("button", { name: "Disable" }));
    await waitFor(() =>
      expect(api.sources.toggle).toHaveBeenCalledWith("remotive", false)
    );
  });

  it("marks notifications read and all read", async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await screen.findByText("New excellent match");
    await user.click(screen.getByRole("button", { name: "Mark read" }));
    await waitFor(() =>
      expect(api.notifications.markRead).toHaveBeenCalledWith("n1")
    );
    await user.click(screen.getByRole("button", { name: "Mark all read" }));
    await waitFor(() => expect(api.notifications.markAllRead).toHaveBeenCalled());
  });

  it("shows an error state when settings fail to load", async () => {
    vi.mocked(api.sources.list).mockRejectedValueOnce(new Error("Backend offline"));
    render(<SettingsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Backend offline");
  });
});
