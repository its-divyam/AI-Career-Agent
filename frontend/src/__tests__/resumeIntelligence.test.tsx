import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import QualityPanel from "@/components/resume/QualityPanel";
import AtsPanel from "@/components/resume/AtsPanel";
import RecommendationsPanel from "@/components/resume/RecommendationsPanel";

const quality = {
  analysis_id: "q1",
  resume_id: "r1",
  total: 78.4,
  breakdown: {
    total: 78.4,
    algorithm: "resume-quality-1",
    categories: [
      {
        category: "contact",
        label: "Contact information",
        weight: 5,
        score: 1,
        weighted: 5,
        details: ["Email present"],
        warnings: ["Phone number missing"],
      },
      {
        category: "skills",
        label: "Skills presentation",
        weight: 15,
        score: 0.6,
        weighted: 9,
        details: [],
        warnings: ["Only 3 skills identified"],
      },
    ],
  },
  issues: [
    {
      code: "missing_phone",
      severity: "medium",
      field: "contact.phone",
      message: "No phone number found",
      suggestion: "Add a phone number with country code",
    },
  ],
  recommendations: [],
  algorithm: "resume-quality-1",
  resume_version: 2,
  created_at: null,
};

const ats = {
  analysis_id: "a1",
  resume_id: "r1",
  job_id: "job-1",
  job_title: "ML Engineer",
  total: 61.2,
  breakdown: {
    total: 61.2,
    algorithm: "ats-compatibility-1",
    categories: [
      {
        category: "required_skills",
        label: "Required skills match",
        weight: 30,
        score: 0.9,
        weighted: 27,
        details: ["3 of 3 required skills matched exactly"],
        warnings: [],
      },
    ],
  },
  requirement_matches: [
    {
      requirement: "Python",
      status: "exact_match",
      match_type: "canonical",
      confidence: 0.95,
      evidence_text: "5 years building backend services in Python",
      evidence_section: "experience",
      evidence_kind: "experience",
      warnings: [],
      score: 1,
    },
    {
      requirement: "Kubernetes",
      status: "missing",
      match_type: "none",
      confidence: 0,
      evidence_text: null,
      evidence_section: null,
      evidence_kind: null,
      warnings: [],
      score: 0,
    },
  ],
  missing_required: ["Kubernetes"],
  missing_preferred: [],
  warnings: ["1.5 years vs 3+ years required"],
  algorithm: "ats-compatibility-1",
  resume_version: 2,
  created_at: null,
};

describe("QualityPanel", () => {
  it("renders score, category breakdown and validation findings", () => {
    render(<QualityPanel resumeId="r1" quality={quality} loading={false} onRun={() => {}} running={false} />);
    expect(screen.getByText("78.4")).toBeInTheDocument();
    expect(screen.getByText("Contact information")).toBeInTheDocument();
    expect(screen.getByText("No phone number found")).toBeInTheDocument();
    expect(screen.getByText(/Add a phone number/)).toBeInTheDocument();
  });

  it("shows an empty state when no analysis exists", () => {
    render(<QualityPanel resumeId="r1" quality={null} loading={false} onRun={() => {}} running={false} />);
    expect(screen.getByText("No quality analysis yet")).toBeInTheDocument();
  });
});

describe("AtsPanel", () => {
  it("renders requirement evidence with match statuses", () => {
    render(
      <AtsPanel
        resumeId="r1"
        jobs={[{ job_id: "job-1", title: "ML Engineer", company: "Acme" }]}
        analysis={ats}
        loading={false}
        running={false}
        selectedJobId="job-1"
        onSelectJob={() => {}}
        onRun={() => {}}
        onAdhocJd={() => {}}
      />
    );
    expect(screen.getByTestId("ats-analysis")).toBeInTheDocument();
    expect(screen.getByText("Python")).toBeInTheDocument();
    expect(screen.getByText(/5 years building backend services in Python/)).toBeInTheDocument();
    expect(screen.getByText("Exact match")).toBeInTheDocument();
    expect(screen.getByText("Missing")).toBeInTheDocument();
  });

  it("shows the empty state before any analysis", () => {
    render(
      <AtsPanel
        resumeId="r1"
        jobs={[]}
        analysis={null}
        loading={false}
        running={false}
        selectedJobId=""
        onSelectJob={() => {}}
        onRun={() => {}}
        onAdhocJd={() => {}}
      />
    );
    expect(screen.getByText("No ATS analysis yet")).toBeInTheDocument();
  });
});

describe("RecommendationsPanel", () => {
  it("orders recommendations by importance and shows corrections", () => {
    render(
      <RecommendationsPanel
        loading={false}
        recommendations={[
          {
            issue: "Low priority formatting note",
            importance: "low",
            explanation: "e",
            evidence: null,
            suggested_correction: "fix later",
            expected_benefit: "b",
            section: null,
          },
          {
            issue: "Required skill not evidenced: Kubernetes",
            importance: "high",
            explanation: "gap",
            evidence: null,
            suggested_correction: "Build real experience with Kubernetes",
            expected_benefit: "closes gap",
            section: "skills",
          },
        ]}
      />
    );
    const items = screen.getAllByRole("listitem");
    expect(items[0].textContent).toContain("Kubernetes");
    expect(screen.getByText(/Build real experience with Kubernetes/)).toBeInTheDocument();
  });

  it("never encourages claiming skills without evidence", () => {
    render(
      <RecommendationsPanel
        loading={false}
        recommendations={[
          {
            issue: "Required skill not evidenced: Kubernetes",
            importance: "high",
            explanation: "The job description lists this as a mandatory requirement",
            evidence: null,
            suggested_correction:
              "Build concrete experience with Kubernetes (course project, contribution, or work assignment) before adding it to your resume.",
            expected_benefit: "Closes a scored requirement gap honestly",
            section: "skills",
          },
        ]}
      />
    );
    const text = screen.getByTestId("recommendation-list").textContent ?? "";
    expect(text).toContain("before adding it to your resume");
    expect(text).not.toMatch(/add Kubernetes to your skills/i);
  });
});
