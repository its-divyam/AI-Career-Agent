"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { JobCard, JobCardFilters } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Button } from "@/components/ui/Button";
import { Card, CardBody } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { SelectField, TextField } from "@/components/ui/Field";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { JobCardView } from "@/components/JobCard";

interface ResumeOption {
  resume_id: string;
  target_role: string;
  ats_score: number;
}

const DEFAULT_FILTERS = {
  classification: "",
  eligibility: "",
  min_score: "",
  work_mode: "",
  source: "",
  sort: "match",
  saved: "",
};

export default function RecommendedJobsPage() {
  const router = useRouter();
  const toast = useToast();
  const [jobs, setJobs] = useState<JobCard[]>([]);
  const [total, setTotal] = useState(0);
  const [resumes, setResumes] = useState<ResumeOption[]>([]);
  const [resumeId, setResumeId] = useState("");
  const [filters, setFilters] = useState(DEFAULT_FILTERS);
  const [appliedFilters, setAppliedFilters] = useState(DEFAULT_FILTERS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  const loadJobs = useCallback(async (current: typeof DEFAULT_FILTERS) => {
    const params: JobCardFilters = { limit: 50, sort: current.sort };
    if (current.classification) params.classification = current.classification;
    if (current.eligibility) params.eligibility = current.eligibility;
    if (current.min_score) params.min_score = Number(current.min_score);
    if (current.work_mode) params.work_mode = current.work_mode;
    if (current.source) params.source = current.source;
    if (current.saved === "saved") params.saved = true;
    if (current.saved === "unsaved") params.saved = false;
    const res = await api.jobs.recommended(params);
    setJobs(res.jobs);
    setTotal(res.total);
  }, []);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    void (async () => {
      try {
        const [resumesData] = await Promise.all([
          api.resume.list().catch(() => []),
          loadJobs(DEFAULT_FILTERS),
        ]);
        setResumes(resumesData);
        if (resumesData.length > 0) setResumeId(resumesData[0].resume_id);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load recommendations");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function applyFilters(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setAppliedFilters(filters);
    try {
      await loadJobs(filters);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to load recommendations";
      setError(msg);
      toast.error(msg);
    }
  }

  async function updateState(
    job: JobCard,
    patch: { is_saved?: boolean; is_excluded?: boolean; reason?: string }
  ) {
    setBusyId(job.job_id);
    setError("");
    try {
      await api.jobs.state(job.job_id, patch);
      toast.success(
        patch.is_excluded
          ? "Job excluded from recommendations."
          : patch.is_saved
            ? "Job saved."
            : "Job updated."
      );
      await loadJobs(appliedFilters);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to update job";
      setError(msg);
      toast.error(msg);
    } finally {
      setBusyId(null);
    }
  }

  async function createApplication(job: JobCard) {
    if (!resumeId) {
      setError("Upload a resume before creating an application.");
      return;
    }
    setBusyId(job.job_id);
    setError("");
    try {
      await api.applications.create(job.job_id, resumeId);
      toast.success("Application created as a draft.");
      await loadJobs(appliedFilters);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to create application";
      setError(msg);
      toast.error(msg);
    } finally {
      setBusyId(null);
    }
  }

  if (loading) {
    return <PageSkeleton label="Loading recommended jobs…" />;
  }

  return (
    <div className="animate-fade-in space-y-6">
      <PageHeader
        title="Recommended jobs"
        description="Ranked per-user matches with eligibility, skill-gap and priority explanations."
        actions={
          <Link
            href="/jobs"
            className="inline-flex items-center gap-1.5 rounded-lg border border-ink-300 bg-white px-3.5 py-2 text-sm font-medium text-ink-700 shadow-sm transition-colors hover:bg-ink-50"
          >
            <Icon name="arrowLeft" size={14} />
            Discover & import jobs
          </Link>
        }
      />

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
        >
          <Icon name="alert" size={15} className="mt-0.5 shrink-0" />
          {error}
        </div>
      )}

      <Card>
        <CardBody>
          <form onSubmit={applyFilters} className="space-y-4">
            <div className="grid gap-3.5 md:grid-cols-3 lg:grid-cols-4">
              <SelectField
                label="Classification"
                value={filters.classification}
                onChange={(e) =>
                  setFilters({ ...filters, classification: e.target.value })
                }
              >
                <option value="">All classifications</option>
                <option value="excellent">Excellent Match</option>
                <option value="strong">Strong Match</option>
                <option value="moderate">Moderate Match</option>
                <option value="low">Low Match</option>
                <option value="needs_review">Needs Review</option>
                <option value="ineligible">Ineligible</option>
              </SelectField>
              <SelectField
                label="Eligibility"
                value={filters.eligibility}
                onChange={(e) =>
                  setFilters({ ...filters, eligibility: e.target.value })
                }
              >
                <option value="">Any eligibility</option>
                <option value="eligible">Eligible</option>
                <option value="meets">Meets</option>
                <option value="needs_review">Needs review</option>
                <option value="ineligible">Ineligible</option>
              </SelectField>
              <TextField
                label="Minimum score"
                type="number"
                min={0}
                max={100}
                value={filters.min_score}
                onChange={(e) =>
                  setFilters({ ...filters, min_score: e.target.value })
                }
                placeholder="e.g. 65"
              />
              <SelectField
                label="Work mode"
                value={filters.work_mode}
                onChange={(e) =>
                  setFilters({ ...filters, work_mode: e.target.value })
                }
              >
                <option value="">Any work mode</option>
                <option value="remote">Remote</option>
                <option value="hybrid">Hybrid</option>
                <option value="onsite">Onsite</option>
              </SelectField>
              <SelectField
                label="Source"
                value={filters.source}
                onChange={(e) => setFilters({ ...filters, source: e.target.value })}
              >
                <option value="">All sources</option>
                <option value="remotive">Remotive</option>
                <option value="arbeitnow">Arbeitnow</option>
                <option value="remoteok">RemoteOK</option>
                <option value="adzuna">Adzuna</option>
                <option value="manual">Manual</option>
                <option value="email">Email</option>
              </SelectField>
              <SelectField
                label="Saved"
                value={filters.saved}
                onChange={(e) => setFilters({ ...filters, saved: e.target.value })}
              >
                <option value="">All jobs</option>
                <option value="saved">Saved only</option>
                <option value="unsaved">Not saved</option>
              </SelectField>
              <SelectField
                label="Sort by"
                value={filters.sort}
                onChange={(e) => setFilters({ ...filters, sort: e.target.value })}
              >
                <option value="match">Best match</option>
                <option value="priority">Highest priority</option>
                <option value="newest">Newest</option>
                <option value="deadline">Deadline soonest</option>
                <option value="company">Company</option>
                <option value="title">Title</option>
              </SelectField>
              <div className="flex items-end gap-2">
                <Button type="submit" className="flex-1">
                  <Icon name="filter" size={14} />
                  Apply filters
                </Button>
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => {
                    setFilters(DEFAULT_FILTERS);
                    setAppliedFilters(DEFAULT_FILTERS);
                    void loadJobs(DEFAULT_FILTERS).catch(() => {});
                  }}
                >
                  Reset
                </Button>
              </div>
            </div>
            {resumes.length > 0 && (
              <div className="max-w-sm border-t border-ink-100 pt-4">
                <SelectField
                  label="Resume for new applications"
                  value={resumeId}
                  onChange={(e) => setResumeId(e.target.value)}
                >
                  {resumes.map((r) => (
                    <option key={r.resume_id} value={r.resume_id}>
                      {r.target_role} (ATS {r.ats_score})
                    </option>
                  ))}
                </SelectField>
              </div>
            )}
          </form>
        </CardBody>
      </Card>

      <div className="flex items-center justify-between gap-2">
        <p className="tnum text-sm text-ink-500">
          {total} recommended job{total === 1 ? "" : "s"}
        </p>
        <Link
          href="/preferences"
          className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline"
        >
          Tune preferences
          <Icon name="chevronRight" size={12} />
        </Link>
      </div>

      {jobs.length === 0 ? (
        <Card>
          <EmptyState
            icon="target"
            title="No recommended jobs match these filters"
            description="Run discovery from the Jobs page or relax your filters. Ineligible jobs are still visible when you filter for them."
            action={
              <Link
                href="/jobs"
                className="text-sm font-medium text-brand-600 hover:underline"
              >
                Go to Jobs →
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="space-y-4">
          {jobs.map((job) => (
            <JobCardView
              key={job.job_id}
              job={job}
              actions={{
                busy: busyId === job.job_id,
                onSave: (j) => void updateState(j, { is_saved: true }),
                onUnsave: (j) => void updateState(j, { is_saved: false }),
                onExclude: (j) =>
                  void updateState(j, {
                    is_excluded: true,
                    reason: "Excluded from recommendations",
                  }),
                onApply: (j) => void createApplication(j),
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}
