const API_BASE = "/api/v1";

function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("token");
}

async function request<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string>),
  };

  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  if (
    options.body &&
    !(options.body instanceof FormData) &&
    !headers["Content-Type"]
  ) {
    headers["Content-Type"] = "application/json";
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });

  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: { message: res.statusText } }));
    throw new Error(err.error?.message || res.statusText || "Request failed");
  }

  return res.json();
}

export const api = {
  auth: {
    signup: (email: string, password: string) =>
      request<{ user_id: string; email: string; access_token: string }>("/auth/signup", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      }),
    login: (email: string, password: string) =>
      request<{ user_id: string; email: string; access_token: string }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      }),
  },
  resume: {
    list: () =>
      request<{
        resume_id: string;
        target_role: string;
        ats_score: number;
        version: number;
        created_at: string | null;
      }[]>("/resumes"),
    upload: (file: File, targetRole: string) => {
      const form = new FormData();
      form.append("file", file);
      form.append("target_role", targetRole);
      return request<{
        resume_id: string;
        parsed: Record<string, unknown>;
        ats_score: number;
        ats_flags: string[];
      }>("/resumes", { method: "POST", body: form });
    },
    get: (id: string) =>
      request<{
        resume_id: string;
        parsed: Record<string, unknown>;
        ats_score: number;
        target_role: string;
        version: number;
      }>(`/resumes/${id}`),
  },
  skillGap: {
    list: () =>
      request<{
        id: string;
        resume_id: string;
        target_role: string;
        have: string[];
        missing: string[];
        recommendations: { skill: string; project_idea: string; resource: string }[];
        interview_questions: { questions: { skill: string | null; question: string }[]; method: string } | null;
        created_at: string | null;
      }[]>("/skill-gap"),
    compute: (resumeId: string, targetRole: string) =>
      request<{
        have: string[];
        missing: string[];
        recommendations: { skill: string; project_idea: string; resource: string }[];
      }>("/skill-gap", {
        method: "POST",
        body: JSON.stringify({ resume_id: resumeId, target_role: targetRole }),
      }),
    interviewQuestions: (gapId: string) =>
      request<{
        skill_gap_id: string;
        target_role: string;
        questions: { skill: string | null; question: string }[];
        method: string;
      }>(`/skill-gap/${gapId}/interview-questions`, { method: "POST" }),
  },
  health: {
    // /health is mounted at the app root, NOT under /api/v1.
    check: () =>
      fetch("/health").then((res) => {
        if (!res.ok) throw new Error("Health check failed");
        return res.json() as Promise<{
          status: string;
          components?: Record<string, string>;
        }>;
      }),
  },
  jobs: {
    list: () =>
      request<{
        job_id: string;
        source: string;
        title: string;
        company: string | null;
        location: string | null;
      }[]>("/jobs"),
    get: (id: string) =>
      request<{
        job_id: string;
        source: string;
        title: string;
        company: string | null;
        location: string | null;
        salary_min: number | null;
        salary_max: number | null;
        salary_currency: string | null;
        raw_description: string | null;
        structured_requirements: { skills?: string[] } | null;
      }>(`/jobs/${id}`),
    searchExternal: (params: {
      keywords?: string;
      location?: string;
      sources?: string[];
      limit?: number;
    }) =>
      request<{
        results: {
          source: string;
          external_id: string;
          title: string;
          company: string | null;
          location: string | null;
          description: string | null;
          url: string | null;
          posted_at: string | null;
          salary_min: number | null;
          salary_max: number | null;
          salary_currency: string | null;
        }[];
        errors: Record<string, string>;
      }>("/jobs/external/search", {
        method: "POST",
        body: JSON.stringify({
          keywords: params.keywords ?? "",
          location: params.location ?? "",
          sources: params.sources ?? null,
          limit: params.limit ?? 10,
        }),
      }),
    importExternal: (job: {
      source: string;
      external_id: string;
      title: string;
      company?: string | null;
      location?: string | null;
      description?: string | null;
      salary_min?: number | null;
      salary_max?: number | null;
      salary_currency?: string | null;
    }) =>
      request<{ job_id: string }>("/jobs/external/import", {
        method: "POST",
        body: JSON.stringify(job),
      }),
  },
  matches: {
    list: () =>
      request<{
        match_id: string;
        job_id: string;
        title: string;
        company: string | null;
        location: string | null;
        match_score: number;
        match_reasons: string[];
        skill_gap: string[];
        created_at: string | null;
      }[]>("/matches"),
    run: (resumeId: string, jobId?: string, topN = 20) =>
      request<{
        status: string;
        matches: {
          job_id: string;
          title: string;
          company: string | null;
          match_score: number;
          match_reasons: string[];
          skill_gap: string[];
        }[];
      }>("/matches/run", {
        method: "POST",
        body: JSON.stringify({ resume_id: resumeId, job_id: jobId ?? null, top_n: topN }),
      }),
  },
  applications: {
    list: () =>
      request<{
        application_id: string;
        status: string;
        draft_resume: Record<string, unknown> | null;
        draft_cover_letter: string | null;
        job_id: string;
        job_title: string;
        company: string | null;
        created_at: string | null;
      }[]>("/applications"),
    create: (jobId: string, resumeId: string) =>
      request<{
        application_id: string;
        status: string;
        draft_resume: Record<string, unknown> | null;
        draft_cover_letter: string | null;
      }>("/applications", {
        method: "POST",
        body: JSON.stringify({ job_id: jobId, resume_id: resumeId }),
      }),
    update: (id: string, patch: { status?: string; draft_cover_letter?: string; draft_resume?: Record<string, unknown> }) =>
      request<{
        application_id: string;
        status: string;
        draft_resume: Record<string, unknown> | null;
        draft_cover_letter: string | null;
      }>(`/applications/${id}`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      }),
    draft: (id: string) =>
      request<{
        task_id: string;
        status: string;
        result?: {
          application_id: string;
          status: string;
          method: string;
          draft_cover_letter: string;
          draft_resume: Record<string, unknown>;
        };
        error?: string | null;
      }>(`/applications/${id}/draft`, { method: "POST" }),
  },
  tasks: {
    skillGap: (resumeId: string, targetRole: string) =>
      request<{
        task_id: string;
        status: string;
        result?: {
          skill_gap_id?: string;
          have: string[];
          missing: string[];
          recommendations: { skill: string; project_idea: string; resource: string }[];
        };
        error?: string | null;
      }>("/tasks/skill-gap", {
        method: "POST",
        body: JSON.stringify({ resume_id: resumeId, target_role: targetRole }),
      }),
    status: (taskId: string) =>
      request<{
        task_id: string;
        status: string;
        result?: Record<string, unknown>;
        error?: string | null;
      }>(`/tasks/${taskId}`),
  },
  reports: {
    generate: () =>
      request<{
        report_id: string;
        week_start: string;
        metrics: Record<string, unknown>;
        markdown: string;
        created_at: string | null;
      }>("/reports/weekly/generate", { method: "POST" }),
    latest: () =>
      request<{
        report_id: string;
        week_start: string;
        metrics: Record<string, unknown>;
        markdown: string;
        created_at: string | null;
      }>("/reports/weekly/latest"),
    list: () =>
      request<{
        report_id: string;
        week_start: string;
        metrics: Record<string, unknown> | null;
        created_at: string | null;
      }[]>("/reports/weekly"),
  },
};
