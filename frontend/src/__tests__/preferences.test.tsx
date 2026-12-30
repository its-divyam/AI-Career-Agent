import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Preferences } from "@/lib/api";

const push = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
}));

vi.mock("@/lib/auth", () => ({
  isLoggedIn: () => true,
}));

const prefs: Preferences = {
  preference_id: "p1",
  preferred_titles: ["AI Engineer"],
  domains: ["Artificial Intelligence"],
  skills: ["Python"],
  locations: ["India", "Remote"],
  work_modes: ["remote", "onsite"],
  employment_types: ["full_time"],
  experience_levels: ["fresher", "entry"],
  salary_min: 500000,
  salary_max: 1500000,
  salary_currency: "INR",
  excluded_companies: [],
  excluded_keywords: [],
  enabled_sources: ["remotive", "manual"],
  freshness_days: 30,
  prioritize_recent: true,
  candidate_location: "Bengaluru",
  work_authorization: "Authorized in India",
  requires_sponsorship: false,
  willing_to_relocate: true,
  availability: "2 weeks",
  salary_expectation: "12 LPA",
  notify_excellent_matches: true,
  notify_strong_matches: true,
  notify_pending_reviews: true,
  notify_deadlines: true,
  notify_source_failures: true,
  auto_discovery_enabled: true,
  created_at: null,
  updated_at: null,
};

vi.mock("@/lib/api", () => ({
  api: {
    preferences: {
      get: vi.fn(),
      update: vi.fn(),
      reset: vi.fn(),
    },
  },
}));

import PreferencesPage from "@/app/preferences/page";
import { api } from "@/lib/api";

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.preferences.get).mockResolvedValue(prefs);
  vi.mocked(api.preferences.update).mockImplementation(async (patch) => ({
    ...prefs,
    ...patch,
  }));
  vi.mocked(api.preferences.reset).mockResolvedValue(prefs);
});

describe("PreferencesPage", () => {
  it("loads and saves edited preferences", async () => {
    const user = userEvent.setup();
    render(<PreferencesPage />);
    expect(await screen.findByText("Job preferences")).toBeInTheDocument();

    const titles = screen.getByLabelText("Preferred job titles");
    await user.clear(titles);
    await user.type(titles, "ML Engineer, AI Engineer");
    await user.click(screen.getByLabelText("Hybrid"));

    await user.click(screen.getByRole("button", { name: "Save preferences" }));

    await waitFor(() => {
      expect(api.preferences.update).toHaveBeenCalledWith(
        expect.objectContaining({
          preferred_titles: ["ML Engineer", "AI Engineer"],
          work_modes: ["remote", "onsite", "hybrid"],
          candidate_location: "Bengaluru",
          requires_sponsorship: false,
          willing_to_relocate: true,
        })
      );
    });
  });

  it("surfaces save errors", async () => {
    vi.mocked(api.preferences.update).mockRejectedValueOnce(
      new Error("salary_min cannot be greater than salary_max")
    );
    const user = userEvent.setup();
    render(<PreferencesPage />);
    await screen.findByText("Job preferences");
    await user.click(screen.getByRole("button", { name: "Save preferences" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "salary_min cannot be greater than salary_max"
    );
  });

  it("resets preferences after confirmation", async () => {
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    render(<PreferencesPage />);
    await screen.findByText("Job preferences");
    await user.click(screen.getByRole("button", { name: "Reset to defaults" }));
    await waitFor(() => expect(api.preferences.reset).toHaveBeenCalled());
    confirmSpy.mockRestore();
  });
});
