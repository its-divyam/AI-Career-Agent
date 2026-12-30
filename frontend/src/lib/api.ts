const API_BASE = "/api/v1";

/** Prioritized improvement recommendation (resume intelligence). */
export interface RecommendationItem {
  issue: string;
  importance: "critical" | "high" | "medium" | "low";
  explanation: string;
  evidence: string | null;
  suggested_correction: string;
  expected_benefit: string;
  section: string | null;
  id?: string;
  created_at?: string | null;
}

/** One JD requirement matched against resume evidence. */
export interface RequirementMatchItem {
  requirement: string;
  status:
    | "exact_match"
    | "strong_contextual_match"
    | "partial_match"
    | "missing"
    | "insufficient_evidence";
  match_type: string;
  confidence: number;
  evidence_text: string | null;
  evidence_section: string | null;
  evidence_kind: string | null;
  warnings: string[];
  score: number;
}

/** Connected-portal status (honest: connection ≠ job-data access). */
export interface PortalConnection {
  provider: string;
  label: string;
  capabilities: Record<string, boolean>;
  approval_requirement: string;
  status:
    | "not_connected"
    | "pending_authorization"
    | "connected"
    | "connected_no_job_access"
    | "disconnected"
    | "error";
  connected: boolean;
  scopes?: string[];
  external_account_label?: string | null;
  token_expires_at?: string | null;
  last_sync_at?: string | null;
  sync_note?: string | null;
  last_error?: string | null;
}

export interface PortalCatalogEntry {
  provider: string;
  label: string;
  homepage: string;
  docs_url: string | null;
  connectable: boolean;
  credentials_configured: boolean;
  requested_scopes: string[];
  capabilities: Record<string, boolean>;
  approval_requirement: string;
  data_notes: string;
  alternatives: string[];
}

function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("token");
}

function authHeaders(options: RequestInit = {}): Record<string, string> {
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

  return headers;
}

async function errorFromResponse(res: Response): Promise<Error> {
  const err = await res.json().catch(() => ({ error: { message: res.statusText } }));
  const detail = typeof err?.detail === "string" ? err.detail : null;
  return new Error(
    err?.error?.message || detail || res.statusText || "Request failed"
  );
}

async function request<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const headers = authHeaders(options);
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });

  if (!res.ok) {
    throw await errorFromResponse(res);
  }

  return res.json();
}

async function requestBlob(
  path: string,
  options: RequestInit = {}
): Promise<{ blob: Blob; filename: string | null }> {
  const headers = authHeaders(options);
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });

  if (!res.ok) {
    throw await errorFromResponse(res);
  }

  const disposition = res.headers?.get?.("Content-Disposition") ?? null;
  let filename: string | null = null;
  if (disposition) {
    const match = /filename="([^"]+)"/i.exec(disposition);
    if (match) filename = match[1];
  }
  return { blob: await res.blob(), filename };
}

function triggerDownload(blob: Blob, filename: string) {
  if (typeof document === "undefined" || typeof URL === "undefined") return;
  if (typeof URL.createObjectURL !== "function") return;
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.rel = "noopener";
  document.body.appendChild(link);
  link.click();
  link.remove();
  if (typeof URL.revokeObjectURL === "function") {
    URL.revokeObjectURL(url);
  }
}

/* ------------------------------------------------------------------ types */

export interface JobCard {
  job_id: string;
  title: string;
  company: string | null;
  location: string | null;
  work_mode: string | null;
  employment_type: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  posted_at: string | null;
  expires_at: string | null;
  source: string;
  url: string | null;
  domain: string | null;
  experience_level: string | null;
  listing_status: string | null;
  discovered_at: string | null;
  last_checked_at: string | null;
  match_score: number | null;
  suitability_score: number | null;
  priority_score: number | null;
  classification: string | null;
  eligibility_status: string | null;
  skill_gaps: string[];
  matched_skills: string[];
  match_reasons: string[];
  score_breakdown: Record<string, unknown> | null;
  explanation: string | null;
  is_saved: boolean;
  is_excluded: boolean;
  excluded_reason: string | null;
  application_status: string | null;
  application_id: string | null;
  excluded_at?: string | null;
}

export interface JobCardFilters {
  min_score?: number;
  max_score?: number;
  eligibility?: string;
  classification?: string;
  domain?: string;
  location?: string;
  work_mode?: string;
  experience_level?: string;
  employment_type?: string;
  source?: string;
  application_status?: string;
  min_salary?: number;
  posted_within_days?: number;
  saved?: boolean;
  include_excluded?: boolean;
  sort?: string;
  limit?: number;
  offset?: number;
}

export interface Preferences {
  preference_id: string;
  preferred_titles: string[];
  domains: string[];
  skills: string[];
  locations: string[];
  work_modes: string[];
  employment_types: string[];
  experience_levels: string[];
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  excluded_companies: string[];
  excluded_keywords: string[];
  enabled_sources: string[];
  freshness_days: number;
  prioritize_recent: boolean;
  candidate_location: string | null;
  work_authorization: string | null;
  requires_sponsorship: boolean | null;
  willing_to_relocate: boolean | null;
  availability: string | null;
  salary_expectation: string | null;
  notify_excellent_matches: boolean;
  notify_strong_matches: boolean;
  notify_pending_reviews: boolean;
  notify_deadlines: boolean;
  notify_source_failures: boolean;
  auto_discovery_enabled: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface DiscoveryRunSummary {
  run_id: string;
  run_key: string;
  run_date: string | null;
  trigger: string;
  status: string;
  started_at: string | null;
  finished_at: string | null;
  stats: Record<string, unknown>;
  error: string | null;
}

export interface SourceHealthEntry {
  runs?: number;
  last_run?: Record<string, unknown> | null;
  last_run_at?: string | null;
  last_success_at?: string | null;
  last_failure_at?: string | null;
  last_error?: string | null;
  jobs_fetched_total?: number;
  jobs_normalized_total?: number;
  jobs_stored_total?: number;
  jobs_rejected_total?: number;
  rate_limit_events?: number;
  error_count?: number;
  avg_duration_ms?: number | null;
}

export interface SourceCatalogItem {
  name: string;
  label: string;
  kind: string;
  description: string;
  homepage: string | null;
  docs_url: string | null;
  requires_credentials: boolean;
  configured: boolean;
  available: boolean;
  supports_auto_fetch: boolean;
  limitations: string;
  status: string;
  reason: string;
  alternative: string | null;
  enabled?: boolean;
  last_run?: Record<string, unknown> | null;
  last_run_at?: string | null;
  last_success_at?: string | null;
  last_failure_at?: string | null;
  last_error?: string | null;
  jobs_fetched_total?: number;
  jobs_normalized_total?: number;
  jobs_stored_total?: number;
  jobs_rejected_total?: number;
  rate_limit_events?: number;
  error_count?: number;
  avg_duration_ms?: number | null;
}

export interface NotificationItem {
  notification_id: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  severity: string;
  is_read: boolean;
  created_at: string | null;
}

export interface ApplicationAnswerItem {
  id: string;
  question_key: string;
  question: string;
  generated_answer: string | null;
  edited_answer: string | null;
  is_user_edited: boolean;
  effective_answer: string | null;
  verification_status: string;
  verification_notes: string[];
  position: number;
  updated_at: string | null;
}

export interface ResumeVariantItem {
  variant_id: string;
  application_id: string | null;
  resume_id: string;
  resume_version: number;
  job_id: string;
  target_title: string;
  target_company: string | null;
  tailored_data: Record<string, unknown> | null;
  tailoring_decisions: unknown;
  verification: Record<string, unknown> | null;
  generation_method: string;
  approval_status: string;
  has_pdf: boolean;
  has_docx: boolean;
  pdf_path: string | null;
  docx_path: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface ApplicationReviewPackage {
  application: Record<string, unknown> & {
    application_id: string;
    status: string;
    draft_cover_letter: string | null;
    draft_resume: Record<string, unknown> | null;
    allowed_next_statuses?: string[] | null;
  };
  job: Record<string, unknown> | null;
  match: Record<string, unknown> | null;
  eligibility: Record<string, unknown> | null;
  original_resume: Record<string, unknown> | null;
  tailored_resume: Record<string, unknown> | null;
  cover_letter: string | null;
  tailoring_decisions: unknown;
  verification: Record<string, unknown> | null;
  warnings: string[];
  answers: ApplicationAnswerItem[];
  variant: ResumeVariantItem | null;
  variant_id: string | null;
  documents: Record<string, string | boolean | null>;
  external_application_url: string | null;
  events: {
    event_id: string;
    from_status: string | null;
    to_status: string;
    actor: string;
    created_at: string | null;
  }[];
  allowed_next_statuses: string[];
  editable: Record<string, boolean>;
}

export interface AnalyticsData {
  range: { days: number; start_date: string; end_date: string };
  jobs_discovered_over_time: { date: string; discovered: number; unique_added: number }[];
  applications_submitted_over_time: { date: string; submitted: number; created: number }[];
  matches_created_over_time: { date: string; matches: number }[];
  match_distribution: {
    counts: Record<string, number>;
    total: number;
    eligibility: Record<string, number>;
  };
  application_status_distribution: {
    counts: Record<string, number>;
    total: number;
  };
  source_performance: Record<string, unknown>[];
  domain_distribution: {
    domain: string;
    matches: number;
    avg_match_score: number | null;
    excellent_matches: number;
    strong_matches: number;
    applications: number;
  }[];
  skill_gap_frequency: {
    skill: string;
    count: number;
    from_matches: number;
    from_analyses: number;
  }[];
  conversion: Record<string, unknown>;
  application_conversion: Record<string, unknown>;
  interview_offer_progress: Record<string, number>;
  summary: Record<string, number>;
}

/* -------------------------------------------------------------------- api */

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
    deleteAccount: () =>
      request<{ user_id: string; deleted: boolean }>("/auth/account", {
        method: "DELETE",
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
    update: (
      id: string,
      patch: { parsed_json?: Record<string, unknown>; target_role?: string }
    ) =>
      request<{ resume_id: string; updated: boolean }>(`/resumes/${id}`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      }),
    remove: (id: string) =>
      request<{ resume_id: string; deleted: boolean }>(`/resumes/${id}`, {
        method: "DELETE",
      }),
  },
  resumeIntel: {
    extraction: (id: string) =>
      request<{
        resume_id: string;
        extraction_id: string | null;
        status: string;
        file_type: string | null;
        extraction_method: string | null;
        page_count: number;
        quality: number;
        parser_provider: string;
        warnings: string[];
        layout: Record<string, unknown>;
        extracted_text: string | null;
        created_at: string | null;
        error: string | null;
      }>(`/resumes/${id}/extraction`),
    patchExtraction: (
      id: string,
      patch: {
        contact?: Partial<Record<"name" | "email" | "phone" | "location", string>>;
        summary?: string;
        skills?: string[];
      }
    ) =>
      request<{
        resume_id: string;
        updated: boolean;
        version?: number;
        changes: { path: string; before: unknown; after: unknown }[];
        hint?: string;
      }>(`/resumes/${id}/extraction`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      }),
    reparse: (id: string, useLlm = true) =>
      request<{ task_id: string; status: string; result?: Record<string, unknown> }>(
        `/resumes/${id}/reparse`,
        { method: "POST", body: JSON.stringify({ use_llm: useLlm }) }
      ),
    runQuality: (id: string) =>
      request<{ task_id: string; status: string; result?: Record<string, unknown> }>(
        `/resumes/${id}/quality`,
        { method: "POST" }
      ),
    getQuality: (id: string) =>
      request<{
        analysis_id: string;
        resume_id: string;
        total: number;
        breakdown: {
          total: number;
          algorithm: string;
          categories: {
            category: string;
            label: string;
            weight: number;
            score: number;
            weighted: number;
            details: string[];
            warnings: string[];
          }[];
        };
        issues: {
          code: string;
          severity: string;
          field: string | null;
          message: string;
          suggestion: string | null;
        }[];
        recommendations: RecommendationItem[];
        algorithm: string;
        resume_version: number;
        created_at: string | null;
      }>(`/resumes/${id}/quality`),
    runAts: (
      id: string,
      body: {
        job_id?: string;
        job_title?: string;
        job_description?: string;
        use_llm?: boolean;
        use_semantic?: boolean;
        reuse_latest?: boolean;
      }
    ) =>
      request<{ task_id: string; status: string; result?: Record<string, unknown> }>(
        `/resumes/${id}/ats/analyze`,
        { method: "POST", body: JSON.stringify(body) }
      ),
    atsHistory: (id: string) =>
      request<
        {
          analysis_id: string;
          job_id: string | null;
          job_title: string | null;
          total: number;
          algorithm: string;
          resume_version: number;
          created_at: string | null;
        }[]
      >(`/resumes/${id}/ats/history`),
    getAts: (id: string, analysisId: string) =>
      request<{
        analysis_id: string;
        resume_id: string;
        job_id: string | null;
        job_title: string | null;
        total: number;
        breakdown: {
          total: number;
          algorithm: string;
          categories: {
            category: string;
            label: string;
            weight: number;
            score: number;
            weighted: number;
            details: string[];
            warnings: string[];
          }[];
        };
        requirement_matches: RequirementMatchItem[];
        missing_required: string[];
        missing_preferred: string[];
        warnings: string[];
        algorithm: string;
        resume_version: number;
        created_at: string | null;
      }>(`/resumes/${id}/ats/${analysisId}`),
    recommendations: (id: string) =>
      request<{ resume_id: string; recommendations: RecommendationItem[] }>(
        `/resumes/${id}/recommendations`
      ),
    revisions: (id: string) =>
      request<
        {
          id: string;
          resume_version: number;
          reason: string;
          changes: unknown;
          created_at: string | null;
        }[]
      >(`/resumes/${id}/revisions`),
  },
  portals: {
    list: () =>
      request<{
        portals: PortalConnection[];
        catalog: PortalCatalogEntry[];
      }>("/portals"),
    connect: (provider: string) =>
      request<{
        provider: string;
        status: string;
        connected?: boolean;
        authorization_url?: string;
        state?: string;
        reason?: string;
        alternatives?: string[];
      }>(`/portals/${provider}/connect`, { method: "POST" }),
    disconnect: (provider: string) =>
      request<{ provider: string; status: string; connected: boolean }>(
        `/portals/${provider}/disconnect`,
        { method: "POST" }
      ),
    refresh: (provider: string) =>
      request<{ provider: string; status: string; connected: boolean }>(
        `/portals/${provider}/refresh`,
        { method: "POST" }
      ),
    callback: (provider: string, code: string, state: string) =>
      request<{ provider: string; status: string; connected: boolean }>(
        `/portals/${provider}/callback?code=${encodeURIComponent(code)}&state=${encodeURIComponent(state)}`
      ),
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
  dashboard: {
    overview: () =>
      request<{
        generated_at: string;
        counts: {
          saved_jobs: number;
          excluded_jobs: number;
          matches_total: number;
          applications_total: number;
          pending_reviews: number;
          unread_notifications: number;
        };
        match_classification: Record<string, number>;
        applications_by_status: Record<string, number>;
        top_opportunities: {
          job_id: string;
          title: string;
          company: string | null;
          location: string | null;
          url: string | null;
          source: string;
          work_mode: string | null;
          match_score: number | null;
          suitability_score: number | null;
          priority_score: number | null;
          classification: string | null;
          eligibility_status: string | null;
          main_reasons: string[];
          skill_gaps: string[];
        }[];
        pending_review_items: {
          application_id: string;
          job_id: string;
          job_title: string;
          company: string | null;
          status: string;
          updated_at: string | null;
          allowed_next_statuses: string[];
        }[];
        upcoming_deadlines: {
          job_id: string;
          title: string;
          company: string | null;
          expires_at: string | null;
          url: string | null;
        }[];
        upcoming_interviews: {
          application_id: string;
          job_title: string;
          company: string | null;
          status: string;
          interview_at: string;
        }[];
        upcoming_followups: {
          application_id: string;
          job_title: string;
          company: string | null;
          status: string;
          follow_up_at: string;
        }[];
        latest_discovery: {
          run_id: string;
          run_date: string | null;
          trigger: string;
          status: string;
          started_at: string | null;
          finished_at: string | null;
          stats: Record<string, unknown>;
          error: string | null;
        } | null;
        latest_daily_report: {
          report_id: string;
          report_date: string | null;
          metrics: Record<string, unknown>;
          updated_at: string | null;
        } | null;
        recent_notifications: NotificationItem[];
        source_issues: {
          source: string;
          last_error: string | null;
          last_failure_at: string | null;
          error_count: number;
        }[];
      }>("/dashboard/overview"),
  },
  discovery: {
    run: () =>
      request<{
        status?: string;
        run_id?: string;
        skipped?: boolean;
        stats?: Record<string, unknown>;
        [key: string]: unknown;
      }>("/discovery/run", { method: "POST" }),
    runs: (limit = 20) =>
      request<DiscoveryRunSummary[]>(`/discovery/runs?limit=${limit}`),
    latest: () => request<DiscoveryRunSummary>("/discovery/latest"),
    getRun: (runId: string) =>
      request<DiscoveryRunSummary & { sources: Record<string, unknown>[] }>(
        `/discovery/runs/${runId}`
      ),
  },
  preferences: {
    get: () => request<Preferences>("/preferences"),
    update: (patch: Partial<Preferences>) =>
      request<Preferences>("/preferences", {
        method: "PATCH",
        body: JSON.stringify(patch),
      }),
    replace: (prefs: Partial<Preferences>) =>
      request<Preferences>("/preferences", {
        method: "PUT",
        body: JSON.stringify(prefs),
      }),
    reset: () => request<Preferences>("/preferences/reset", { method: "POST" }),
  },
  profile: {
    get: () =>
      request<Record<string, unknown> & {
        resume_id: string;
        resume_version: number;
        target_role: string;
        name: string | null;
        email: string | null;
        phone: string | null;
        location: string | null;
        skills: string[];
        normalized_skills: string[];
        years_experience: number | null;
        degree: string | null;
        degree_field: string | null;
        graduation_year: number | null;
        summary: string | null;
        missing_fields: string[];
        edit_hint?: string;
      }>("/profile"),
  },
  sources: {
    list: () =>
      request<{
        sources: SourceCatalogItem[];
        enabled_sources: string[];
        fetchable_sources: string[];
        unsupported_platforms: string[];
      }>("/sources"),
    toggle: (source: string, enabled: boolean) =>
      request<{ source: string; enabled: boolean; enabled_sources: string[] }>(
        `/sources/${source}`,
        {
          method: "PATCH",
          body: JSON.stringify({ enabled }),
        }
      ),
    health: (source: string) =>
      request<{
        source: string;
        info: Record<string, unknown>;
        adapter: Record<string, unknown> | null;
        history: SourceHealthEntry;
      }>(`/sources/${source}/health`),
  },
  notifications: {
    list: (params?: {
      unread_only?: boolean;
      kind?: string;
      limit?: number;
      offset?: number;
    }) => {
      const query = new URLSearchParams();
      if (params?.unread_only) query.set("unread_only", "true");
      if (params?.kind) query.set("kind", params.kind);
      if (params?.limit != null) query.set("limit", String(params.limit));
      if (params?.offset != null) query.set("offset", String(params.offset));
      const suffix = query.toString() ? `?${query.toString()}` : "";
      return request<{
        notifications: NotificationItem[];
        total: number;
        unread_count: number;
        limit: number;
        offset: number;
      }>(`/notifications${suffix}`);
    },
    unreadCount: () =>
      request<{ unread_count: number; total: number }>(
        "/notifications/unread-count"
      ),
    markRead: (id: string) =>
      request<NotificationItem>(`/notifications/${id}/read`, {
        method: "PATCH",
      }),
    update: (id: string, isRead: boolean) =>
      request<NotificationItem>(`/notifications/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_read: isRead }),
      }),
    markAllRead: () =>
      request<{ marked_read: number; unread_count: number }>(
        "/notifications/read-all",
        { method: "POST" }
      ),
  },
  jobs: {
    list: () =>
      request<{
        job_id: string;
        source: string;
        title: string;
        company: string | null;
        location: string | null;
        salary_min?: number | null;
        salary_max?: number | null;
        salary_currency?: string | null;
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
        url?: string | null;
        posted_at?: string | null;
        expires_at?: string | null;
        work_mode?: string | null;
        employment_type?: string | null;
        domain?: string | null;
        experience_level?: string | null;
        listing_status?: string | null;
      }>(`/jobs/${id}`),
    recommended: (filters: JobCardFilters = {}) => {
      const query = new URLSearchParams();
      for (const [key, value] of Object.entries(filters)) {
        if (value !== undefined && value !== null && value !== "") {
          query.set(key, String(value));
        }
      }
      const suffix = query.toString() ? `?${query.toString()}` : "";
      return request<{ jobs: JobCard[]; total: number }>(
        `/jobs/recommended${suffix}`
      );
    },
    saved: (params?: { limit?: number; offset?: number }) => {
      const query = new URLSearchParams();
      if (params?.limit != null) query.set("limit", String(params.limit));
      if (params?.offset != null) query.set("offset", String(params.offset));
      const suffix = query.toString() ? `?${query.toString()}` : "";
      return request<{ jobs: JobCard[]; total: number }>(
        `/jobs/saved${suffix}`
      );
    },
    excluded: (params?: { limit?: number; offset?: number }) => {
      const query = new URLSearchParams();
      if (params?.limit != null) query.set("limit", String(params.limit));
      if (params?.offset != null) query.set("offset", String(params.offset));
      const suffix = query.toString() ? `?${query.toString()}` : "";
      return request<{ jobs: JobCard[]; total: number }>(
        `/jobs/excluded${suffix}`
      );
    },
    state: (
      jobId: string,
      patch: { is_saved?: boolean; is_excluded?: boolean; reason?: string }
    ) =>
      request<{
        job_id: string;
        is_saved: boolean;
        is_excluded: boolean;
        reason: string | null;
        updated_at: string | null;
      }>(`/jobs/${jobId}/state`, {
        method: "PATCH",
        body: JSON.stringify(patch),
      }),
    analysis: (jobId: string) =>
      request<{
        job: JobCard;
        job_detail: Record<string, unknown>;
        match: Record<string, unknown> | null;
        eligibility: Record<string, unknown> | null;
        skill_gap: Record<string, unknown> | null;
        state: { is_saved: boolean; is_excluded: boolean; reason: string | null };
        application: Record<string, unknown> | null;
        match_reasons: string[];
        explanation: string | null;
      }>(`/jobs/${jobId}/analysis`),
    importJob: (job: {
      source?: string;
      external_id?: string | null;
      title?: string | null;
      company?: string | null;
      location?: string | null;
      description?: string | null;
      raw_description?: string | null;
      url?: string | null;
      salary_min?: number | null;
      salary_max?: number | null;
      salary_currency?: string | null;
      posted_at?: string | null;
      expires_at?: string | null;
      work_mode?: string | null;
      employment_type?: string | null;
      remote?: boolean | null;
    }) =>
      request<{
        job_id: string;
        status: string;
        dedup_reason: string | null;
        title: string;
        company: string | null;
        source: string;
        external_id: string;
        url: string | null;
      }>("/jobs/import", {
        method: "POST",
        body: JSON.stringify(job),
      }),
    importBulk: (jobs: Record<string, unknown>[]) =>
      request<ImportSummary>("/jobs/import/bulk", {
        method: "POST",
        body: JSON.stringify({ jobs }),
      }),
    importCsv: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return request<ImportSummary>("/jobs/import/csv", {
        method: "POST",
        body: form,
      });
    },
    importEmail: (text: string, maxJobs = 25) =>
      request<ImportSummary>("/jobs/import/email", {
        method: "POST",
        body: JSON.stringify({ text, max_jobs: maxJobs }),
      }),
    importEmailFile: (file: File, maxJobs = 25) => {
      const form = new FormData();
      form.append("file", file);
      return request<ImportSummary>(
        `/jobs/import/email/file?max_jobs=${maxJobs}`,
        { method: "POST", body: form }
      );
    },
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
      url?: string | null;
      posted_at?: string | null;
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
        rank?: number | null;
        match_reasons: string[];
        skill_gap: string[];
        created_at: string | null;
        suitability_score?: number | null;
        priority_score?: number | null;
        classification?: string | null;
        eligibility_status?: string | null;
        score_breakdown?: Record<string, unknown> | null;
        evaluated_at?: string | null;
      }[]>("/matches"),
    run: (resumeId: string, jobId?: string, topN = 20) =>
      request<{
        status: string;
        count?: number;
        matches: {
          job_id: string;
          title: string;
          company: string | null;
          match_score: number;
          match_reasons: string[];
          skill_gap: string[];
          suitability_score?: number | null;
          priority_score?: number | null;
          classification?: string | null;
          eligibility_status?: string | null;
          score_breakdown?: Record<string, unknown> | null;
          explanation?: string | null;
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
        job_url?: string | null;
        notes?: string | null;
        recruiter_name?: string | null;
        recruiter_email?: string | null;
        recruiter_phone?: string | null;
        interview_at?: string | null;
        follow_up_at?: string | null;
        rejection_reason?: string | null;
        approved_at?: string | null;
        applied_at?: string | null;
        updated_at?: string | null;
        allowed_next_statuses?: string[] | null;
      }[]>("/applications"),
    get: (id: string) =>
      request<Record<string, unknown> & {
        application_id: string;
        status: string;
        draft_resume: Record<string, unknown> | null;
        draft_cover_letter: string | null;
        allowed_next_statuses?: string[] | null;
      }>(`/applications/${id}`),
    create: (jobId: string, resumeId: string) =>
      request<{
        application_id: string;
        status: string;
        draft_resume: Record<string, unknown> | null;
        draft_cover_letter: string | null;
        allowed_next_statuses?: string[] | null;
      }>("/applications", {
        method: "POST",
        body: JSON.stringify({ job_id: jobId, resume_id: resumeId }),
      }),
    update: (
      id: string,
      patch: {
        status?: string;
        draft_cover_letter?: string;
        draft_resume?: Record<string, unknown>;
        job_url?: string | null;
        notes?: string | null;
        recruiter_name?: string | null;
        recruiter_email?: string | null;
        recruiter_phone?: string | null;
        interview_at?: string | null;
        follow_up_at?: string | null;
        rejection_reason?: string | null;
      }
    ) =>
      request<{
        application_id: string;
        status: string;
        draft_resume: Record<string, unknown> | null;
        draft_cover_letter: string | null;
        allowed_next_statuses?: string[] | null;
        [key: string]: unknown;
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
    prepare: (id: string) =>
      request<Record<string, unknown>>(`/applications/${id}/prepare`, {
        method: "POST",
      }),
    review: (id: string) =>
      request<ApplicationReviewPackage>(`/applications/${id}/review`),
    events: (id: string) =>
      request<ApplicationReviewPackage["events"]>(`/applications/${id}/events`),
    answers: (id: string) =>
      request<{ application_id: string; answers: ApplicationAnswerItem[] }>(
        `/applications/${id}/answers`
      ),
    updateAnswer: (id: string, questionKey: string, editedAnswer: string | null) =>
      request<ApplicationAnswerItem>(
        `/applications/${id}/answers/${encodeURIComponent(questionKey)}`,
        {
          method: "PATCH",
          body: JSON.stringify({ edited_answer: editedAnswer }),
        }
      ),
    variants: (id: string) =>
      request<{ application_id: string; variants: ResumeVariantItem[] }>(
        `/applications/${id}/variants`
      ),
    variant: (id: string, variantId: string) =>
      request<ResumeVariantItem>(
        `/applications/${id}/variants/${variantId}`
      ),
    updateVariant: (
      id: string,
      variantId: string,
      approvalStatus: "draft" | "approved" | "rejected"
    ) =>
      request<ResumeVariantItem>(
        `/applications/${id}/variants/${variantId}`,
        {
          method: "PATCH",
          body: JSON.stringify({ approval_status: approvalStatus }),
        }
      ),
    regenerateDocuments: (id: string) =>
      request<Record<string, unknown>>(
        `/applications/${id}/regenerate-documents`,
        { method: "POST" }
      ),
    downloadDocument: async (
      id: string,
      docType: "resume" | "cover_letter" | "answers",
      format: "pdf" | "docx" = "pdf"
    ) => {
      const { blob, filename } = await requestBlob(
        `/applications/${id}/documents/${docType}?format=${format}`
      );
      const name = filename || `${docType}_${id}.${format}`;
      triggerDownload(blob, name);
      return blob;
    },
    downloadVariant: async (
      id: string,
      variantId: string,
      format: "pdf" | "docx" = "pdf"
    ) => {
      const { blob, filename } = await requestBlob(
        `/applications/${id}/variants/${variantId}/download?format=${format}`
      );
      const name = filename || `resume_${variantId}.${format}`;
      triggerDownload(blob, name);
      return blob;
    },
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
    get: (reportId: string) =>
      request<{
        report_id: string;
        week_start: string;
        metrics: Record<string, unknown>;
        markdown: string;
        created_at: string | null;
      }>(`/reports/weekly/${reportId}`),
    dailyList: (limit = 30) =>
      request<{
        report_id: string;
        report_date: string;
        metrics: Record<string, unknown>;
        created_at: string | null;
        updated_at: string | null;
      }[]>(`/reports/daily?limit=${limit}`),
    dailyLatest: () =>
      request<{
        report_id: string;
        report_date: string;
        metrics: Record<string, unknown>;
        markdown: string;
        created_at: string | null;
        updated_at: string | null;
      }>("/reports/daily/latest"),
    dailyGenerate: (reportDate?: string) => {
      const suffix = reportDate
        ? `?report_date=${encodeURIComponent(reportDate)}`
        : "";
      return request<{
        report_id: string;
        report_date: string;
        metrics: Record<string, unknown>;
        markdown: string;
        created_at: string | null;
        updated_at: string | null;
      }>(`/reports/daily/generate${suffix}`, { method: "POST" });
    },
    dailyGet: (reportRef: string) =>
      request<{
        report_id: string;
        report_date: string;
        metrics: Record<string, unknown>;
        markdown: string;
        created_at: string | null;
        updated_at: string | null;
      }>(`/reports/daily/${encodeURIComponent(reportRef)}`),
    analytics: (days = 30) =>
      request<AnalyticsData>(`/reports/analytics?days=${days}`),
  },
};

export interface ImportSummary {
  total: number;
  processed: number;
  inserted: number;
  updated: number;
  duplicates: number;
  rejected: number;
  results: {
    job_id: string;
    status: string;
    dedup_reason: string | null;
    title: string;
    company: string | null;
    source: string;
    external_id: string;
    url: string | null;
  }[];
  errors: { index: number; error: string }[];
  parsed?: number;
}
