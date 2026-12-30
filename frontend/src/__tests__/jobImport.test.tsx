import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

vi.mock("@/lib/api", () => ({
  api: {
    jobs: {
      importJob: vi.fn(),
      importEmail: vi.fn(),
      importCsv: vi.fn(),
      importEmailFile: vi.fn(),
    },
  },
}));

import { JobImportPanel } from "@/components/JobImportPanel";
import { api } from "@/lib/api";

const inserted = {
  job_id: "j1",
  status: "inserted",
  dedup_reason: null,
  title: "AI Engineer",
  company: "Acme",
  source: "linkedin",
  external_id: "ext-1",
  url: "https://linkedin.example/jobs/1",
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.jobs.importJob).mockResolvedValue(inserted);
  vi.mocked(api.jobs.importEmail).mockResolvedValue({
    total: 1,
    processed: 1,
    inserted: 1,
    updated: 0,
    duplicates: 0,
    rejected: 0,
    results: [inserted],
    errors: [],
    parsed: 1,
  });
  vi.mocked(api.jobs.importCsv).mockResolvedValue({
    total: 2,
    processed: 2,
    inserted: 1,
    updated: 0,
    duplicates: 1,
    rejected: 0,
    results: [inserted],
    errors: [],
  });
});

describe("JobImportPanel", () => {
  it("imports a pasted job from an unsupported platform", async () => {
    const onImported = vi.fn();
    const user = userEvent.setup();
    render(<JobImportPanel onImported={onImported} />);

    await user.selectOptions(screen.getByLabelText("Import source"), "linkedin");
    await user.type(screen.getByLabelText("Job title"), "AI Engineer");
    await user.type(screen.getByLabelText("Company"), "Acme");
    await user.type(screen.getByLabelText("Job URL"), "https://linkedin.example/jobs/1");
    await user.click(screen.getByRole("button", { name: "Import job" }));

    await waitFor(() =>
      expect(api.jobs.importJob).toHaveBeenCalledWith({
        source: "linkedin",
        title: "AI Engineer",
        company: "Acme",
        location: null,
        url: "https://linkedin.example/jobs/1",
        description: null,
      })
    );
    expect(await screen.findByText("inserted 1")).toBeInTheDocument();
    expect(onImported).toHaveBeenCalled();
  });

  it("requires a title or URL and surfaces import errors", async () => {
    const user = userEvent.setup();
    render(<JobImportPanel />);
    await user.click(screen.getByRole("button", { name: "Import job" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Provide a job title or a job URL."
    );

    vi.mocked(api.jobs.importJob).mockRejectedValueOnce(
      new Error("Unsupported import source")
    );
    await user.type(screen.getByLabelText("Job title"), "AI Engineer");
    await user.click(screen.getByRole("button", { name: "Import job" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Unsupported import source"
    );
  });

  it("imports job-alert email text and CSV files", async () => {
    const user = userEvent.setup();
    render(<JobImportPanel />);
    await user.type(
      screen.getByLabelText("Job alert email text"),
      "Subject: Jobs\nAI Engineer at Acme"
    );
    await user.click(screen.getByRole("button", { name: "Import email text" }));
    await waitFor(() =>
      expect(api.jobs.importEmail).toHaveBeenCalledWith(
        "Subject: Jobs\nAI Engineer at Acme"
      )
    );

    const csv = new File(["title,company\nAI Engineer,Acme\n"], "jobs.csv", {
      type: "text/csv",
    });
    await user.upload(screen.getByLabelText("Upload jobs CSV"), csv);
    await waitFor(() => expect(api.jobs.importCsv).toHaveBeenCalledWith(csv));
  });
});
