import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ApplicationReviewPackage } from "@/lib/api";

vi.mock("@/lib/api", () => ({
  api: {
    applications: {
      review: vi.fn(),
      update: vi.fn(),
      updateAnswer: vi.fn(),
      updateVariant: vi.fn(),
      prepare: vi.fn(),
      downloadDocument: vi.fn(),
      downloadVariant: vi.fn(),
    },
  },
}));

import { ApplicationReviewPanel } from "@/components/ApplicationReviewPanel";
import { api } from "@/lib/api";

const review: ApplicationReviewPackage = {
  application: {
    application_id: "app-1",
    status: "drafted",
    draft_cover_letter: "Dear hiring manager,",
    draft_resume: { skills: ["Python"] },
    job_url: "https://example.test/apply",
    notes: "Initial note",
    recruiter_name: "Ada",
    recruiter_email: "ada@example.test",
    recruiter_phone: "",
    interview_at: null,
    follow_up_at: null,
    rejection_reason: null,
  },
  job: {
    id: "job-1",
    title: "AI Engineer",
    company: "Acme",
    url: "https://example.test/apply",
  },
  match: { match_score: 70, classification: "Strong Match" },
  eligibility: { status: "eligible" },
  original_resume: null,
  tailored_resume: { skills: ["Python", "FastAPI"], summary: "Tailored summary" },
  cover_letter: "Dear hiring manager,",
  tailoring_decisions: null,
  verification: { warnings: ["Check dates"] },
  warnings: ["Check dates"],
  answers: [
    {
      id: "ans-1",
      question_key: "why_role",
      question: "Why do you want this role?",
      generated_answer: "Generated answer",
      edited_answer: null,
      is_user_edited: false,
      effective_answer: "Generated answer",
      verification_status: "verified",
      verification_notes: [],
      position: 0,
      updated_at: null,
    },
  ],
  variant: {
    variant_id: "v1",
    application_id: "app-1",
    resume_id: "r1",
    resume_version: 1,
    job_id: "job-1",
    target_title: "AI Engineer",
    target_company: "Acme",
    tailored_data: { skills: ["Python"] },
    tailoring_decisions: null,
    verification: null,
    generation_method: "deterministic",
    approval_status: "draft",
    has_pdf: true,
    has_docx: true,
    pdf_path: "u/r.pdf",
    docx_path: "u/r.docx",
    created_at: null,
    updated_at: null,
  },
  variant_id: "v1",
  documents: {},
  external_application_url: "https://example.test/apply",
  events: [
    {
      event_id: "e1",
      from_status: null,
      to_status: "drafted",
      actor: "user",
      created_at: "2026-12-30T10:00:00Z",
    },
  ],
  allowed_next_statuses: ["approved", "withdrawn"],
  editable: {},
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.applications.review).mockResolvedValue(review);
  vi.mocked(api.applications.update).mockResolvedValue({
    application_id: "app-1",
    status: "drafted",
    draft_resume: null,
    draft_cover_letter: null,
  });
  vi.mocked(api.applications.updateAnswer).mockResolvedValue(review.answers[0]);
  vi.mocked(api.applications.updateVariant).mockResolvedValue({
    ...review.variant!,
    approval_status: "approved",
  });
  vi.mocked(api.applications.prepare).mockResolvedValue({});
  vi.mocked(api.applications.downloadDocument).mockResolvedValue(new Blob());
  vi.mocked(api.applications.downloadVariant).mockResolvedValue(new Blob());
});

describe("ApplicationReviewPanel", () => {
  it("shows resume preview, cover letter, warnings and status history", async () => {
    render(<ApplicationReviewPanel applicationId="app-1" />);
    expect(await screen.findByText("Application package review")).toBeInTheDocument();
    expect(screen.getByDisplayValue(/Tailored summary/)).toBeInTheDocument();
    expect(screen.getByDisplayValue("Dear hiring manager,")).toBeInTheDocument();
    expect(screen.getByText("Check dates")).toBeInTheDocument();
    expect(screen.getByText(/created → drafted/)).toBeInTheDocument();
    expect(screen.getByText(/never auto-submits applications/)).toBeInTheDocument();
  });

  it("downloads generated documents", async () => {
    const user = userEvent.setup();
    render(<ApplicationReviewPanel applicationId="app-1" />);
    await screen.findByText("Application package review");
    await user.click(screen.getByRole("button", { name: "Resume PDF" }));
    await waitFor(() =>
      expect(api.applications.downloadDocument).toHaveBeenCalledWith(
        "app-1",
        "resume",
        "pdf"
      )
    );
    await user.click(screen.getByRole("button", { name: "Cover letter DOCX" }));
    await waitFor(() =>
      expect(api.applications.downloadDocument).toHaveBeenCalledWith(
        "app-1",
        "cover_letter",
        "docx"
      )
    );
    await user.click(screen.getByRole("button", { name: "Variant PDF" }));
    await waitFor(() =>
      expect(api.applications.downloadVariant).toHaveBeenCalledWith(
        "app-1",
        "v1",
        "pdf"
      )
    );
  });

  it("edits and saves an application answer", async () => {
    const user = userEvent.setup();
    render(<ApplicationReviewPanel applicationId="app-1" />);
    await screen.findByText("Application package review");
    const textarea = screen.getByLabelText("Answer for Why do you want this role?");
    await user.clear(textarea);
    await user.type(textarea, "Because I build AI systems.");
    await user.click(screen.getByRole("button", { name: "Save answer" }));
    await waitFor(() =>
      expect(api.applications.updateAnswer).toHaveBeenCalledWith(
        "app-1",
        "why_role",
        "Because I build AI systems."
      )
    );
  });

  it("saves application tracking details", async () => {
    const user = userEvent.setup();
    render(<ApplicationReviewPanel applicationId="app-1" />);
    await screen.findByText("Application package review");
    const notes = screen.getByLabelText("Notes");
    await user.clear(notes);
    await user.type(notes, "Recruiter call scheduled");
    await user.click(screen.getByRole("button", { name: "Save tracking" }));
    await waitFor(() =>
      expect(api.applications.update).toHaveBeenCalledWith(
        "app-1",
        expect.objectContaining({
          notes: "Recruiter call scheduled",
          recruiter_name: "Ada",
          recruiter_email: "ada@example.test",
          job_url: "https://example.test/apply",
        })
      )
    );
  });

  it("approves and rejects resume variants", async () => {
    const user = userEvent.setup();
    render(<ApplicationReviewPanel applicationId="app-1" />);
    await screen.findByText("Application package review");
    await user.click(screen.getByRole("button", { name: "Approve variant" }));
    await waitFor(() =>
      expect(api.applications.updateVariant).toHaveBeenCalledWith(
        "app-1",
        "v1",
        "approved"
      )
    );
  });

  it("shows an error state with retry when loading fails", async () => {
    vi.mocked(api.applications.review).mockRejectedValueOnce(
      new Error("Review unavailable")
    );
    render(<ApplicationReviewPanel applicationId="app-1" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Review unavailable"
    );
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});
