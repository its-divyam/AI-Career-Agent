import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ApplicationReviewPackage } from "@/lib/api";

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
    children: React.ReactNode;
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
    resume: { list: vi.fn(), get: vi.fn() },
    profile: { get: vi.fn() },
    applications: {
      list: vi.fn(),
      review: vi.fn(),
      prepare: vi.fn(),
      updateVariant: vi.fn(),
      downloadDocument: vi.fn(),
    },
    jobs: { list: vi.fn() },
    tasks: { status: vi.fn() },
    resumeIntel: {
      extraction: vi.fn(),
      getQuality: vi.fn(),
      runQuality: vi.fn(),
      atsHistory: vi.fn(),
      getAts: vi.fn(),
      runAts: vi.fn(),
      recommendations: vi.fn(),
      patchExtraction: vi.fn(),
      reparse: vi.fn(),
      revisions: vi.fn(),
    },
  },
}));

import ResumeStudioPage from "@/app/resume-studio/page";
import { api } from "@/lib/api";

const review: ApplicationReviewPackage = {
  application: {
    application_id: "app-1",
    status: "drafted",
    draft_cover_letter: "Dear hiring manager,",
    draft_resume: { skills: ["Python"] },
  },
  job: { id: "job-1", title: "AI Engineer", company: "Acme" },
  match: null,
  eligibility: null,
  original_resume: null,
  tailored_resume: { skills: ["Python", "FastAPI"], summary: "Tailored summary" },
  cover_letter: "Dear hiring manager,",
  tailoring_decisions: null,
  verification: null,
  warnings: [],
  answers: [],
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
  external_application_url: null,
  events: [],
  allowed_next_statuses: ["approved"],
  editable: {},
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.resume.list).mockResolvedValue([
    {
      resume_id: "r1",
      target_role: "AI Engineer",
      ats_score: 82,
      version: 2,
      created_at: null,
    },
  ]);
  vi.mocked(api.resume.get).mockResolvedValue({
    resume_id: "r1",
    parsed: { skills: ["Python"], name: "Ada Lovelace" },
    ats_score: 82,
    target_role: "AI Engineer",
    version: 2,
  });
  vi.mocked(api.profile.get).mockResolvedValue({
    resume_id: "r1",
    resume_version: 2,
    target_role: "AI Engineer",
    name: "Ada Lovelace",
    email: "ada@example.test",
    phone: null,
    location: "Bengaluru",
    skills: ["Python", "FastAPI"],
    normalized_skills: ["python", "fastapi"],
    years_experience: 2,
    degree: "B.Tech",
    degree_field: "Computer Science",
    graduation_year: 2024,
    summary: "Builder",
    missing_fields: ["availability"],
    edit_hint: "Correct resume facts via PATCH /resumes/{resume_id}",
  });
  vi.mocked(api.applications.list).mockResolvedValue([
    {
      application_id: "app-1",
      job_id: "job-1",
      job_title: "AI Engineer",
      company: "Acme",
      status: "drafted",
      draft_resume: null,
      draft_cover_letter: null,
      created_at: null,
    },
  ]);
  vi.mocked(api.applications.review).mockResolvedValue(review);
  vi.mocked(api.applications.prepare).mockResolvedValue({});
  vi.mocked(api.applications.updateVariant).mockResolvedValue({
    ...review.variant!,
    approval_status: "approved",
  });
  vi.mocked(api.applications.downloadDocument).mockResolvedValue(new Blob());
  vi.mocked(api.jobs.list).mockResolvedValue([]);
  vi.mocked(api.tasks.status).mockResolvedValue({ task_id: "t1", status: "PENDING" });
  vi.mocked(api.resumeIntel.extraction).mockResolvedValue({
    resume_id: "r1",
    extraction_id: "e1",
    status: "completed",
    file_type: "pdf",
    extraction_method: "pymupdf",
    page_count: 1,
    quality: 0.95,
    parser_provider: "local",
    warnings: [],
    layout: {},
    extracted_text: "PROFESSIONAL SUMMARY",
    created_at: null,
    error: null,
  });
  vi.mocked(api.resumeIntel.getQuality).mockRejectedValue(new Error("none"));
  vi.mocked(api.resumeIntel.atsHistory).mockResolvedValue([]);
  vi.mocked(api.resumeIntel.getAts).mockRejectedValue(new Error("none"));
  vi.mocked(api.resumeIntel.recommendations).mockResolvedValue({
    resume_id: "r1",
    recommendations: [],
  });
});

describe("ResumeStudioPage", () => {
  it("shows parsed profile, parsed resume preview and tailored package", async () => {
    render(<ResumeStudioPage />);
    expect(await screen.findByText("Candidate profile")).toBeInTheDocument();
    expect(await screen.findByText("Ada Lovelace")).toBeInTheDocument();
    expect(screen.getByText("2 years")).toBeInTheDocument();
    expect(await screen.findByText(/Tailored summary/)).toBeInTheDocument();
    // Scores overview distinguishes the two score types.
    expect(screen.getByText("Resume quality score")).toBeInTheDocument();
    expect(screen.getByText("Job ATS score")).toBeInTheDocument();
  });

  it("downloads package documents and approves a variant", async () => {
    const user = userEvent.setup();
    render(<ResumeStudioPage />);
    await screen.findByText(/Tailored summary/);
    await user.click(screen.getByRole("button", { name: "Resume PDF" }));
    await waitFor(() =>
      expect(api.applications.downloadDocument).toHaveBeenCalledWith(
        "app-1",
        "resume",
        "pdf"
      )
    );
    await user.click(screen.getByRole("button", { name: "Approve variant" }));
    await waitFor(() =>
      expect(api.applications.updateVariant).toHaveBeenCalledWith(
        "app-1",
        "v1",
        "approved"
      )
    );
  });
});
