"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { JobCard } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { SelectField } from "@/components/ui/Field";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { Tabs } from "@/components/ui/Tabs";
import { useToast } from "@/components/ui/Toast";
import { JobCardView } from "@/components/JobCard";

export default function SavedJobsPage() {
  const router = useRouter();
  const toast = useToast();
  const [tab, setTab] = useState<"saved" | "excluded">("saved");
  const [saved, setSaved] = useState<JobCard[]>([]);
  const [excluded, setExcluded] = useState<JobCard[]>([]);
  const [resumes, setResumes] = useState<{ resume_id: string; target_role: string }[]>([]);
  const [resumeId, setResumeId] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [savedRes, excludedRes] = await Promise.all([
      api.jobs.saved(),
      api.jobs.excluded(),
    ]);
    setSaved(savedRes.jobs);
    setExcluded(excludedRes.jobs);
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
          load(),
        ]);
        setResumes(resumesData);
        if (resumesData.length > 0) setResumeId(resumesData[0].resume_id);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load saved jobs");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function updateState(
    job: JobCard,
    patch: { is_saved?: boolean; is_excluded?: boolean; reason?: string },
    message: string
  ) {
    setBusyId(job.job_id);
    setError("");
    try {
      await api.jobs.state(job.job_id, patch);
      toast.success(message);
      await load();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Update failed";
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
      await load();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to create application";
      setError(msg);
      toast.error(msg);
    } finally {
      setBusyId(null);
    }
  }

  if (loading) {
    return <PageSkeleton label="Loading saved jobs…" />;
  }

  const jobs = tab === "saved" ? saved : excluded;

  return (
    <div className="animate-fade-in space-y-6">
      <PageHeader
        title="Saved jobs"
        description="Jobs you bookmarked, plus roles you excluded from recommendations."
        actions={
          <Link
            href="/jobs/recommended"
            className="inline-flex items-center gap-1.5 rounded-lg border border-ink-300 bg-white px-3.5 py-2 text-sm font-medium text-ink-700 shadow-sm transition-colors hover:bg-ink-50"
          >
            Browse recommendations
            <Icon name="arrowRight" size={14} />
          </Link>
        }
      />

      <div className="flex flex-wrap items-end justify-between gap-4">
        <Tabs
          label="Saved jobs views"
          value={tab}
          onChange={(key) => setTab(key as "saved" | "excluded")}
          tabs={[
            { key: "saved", label: "Saved", count: saved.length },
            { key: "excluded", label: "Excluded", count: excluded.length },
          ]}
        />
        {resumes.length > 0 && (
          <div className="w-full max-w-xs">
            <SelectField
              label="Resume for new applications"
              value={resumeId}
              onChange={(e) => setResumeId(e.target.value)}
            >
              {resumes.map((r) => (
                <option key={r.resume_id} value={r.resume_id}>
                  {r.target_role}
                </option>
              ))}
            </SelectField>
          </div>
        )}
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
        >
          <Icon name="alert" size={15} className="mt-0.5 shrink-0" />
          {error}
        </div>
      )}

      {jobs.length === 0 ? (
        <Card>
          <EmptyState
            icon={tab === "saved" ? "bookmark" : "close"}
            title={tab === "saved" ? "No saved jobs yet" : "No excluded jobs"}
            description={
              tab === "saved"
                ? "Save roles from Recommended Jobs to keep track of them here."
                : "Excluded jobs are hidden from recommendations until restored."
            }
            action={
              <Link
                href="/jobs/recommended"
                className="text-sm font-medium text-brand-600 hover:underline"
              >
                Open Recommended Jobs →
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
                onUnsave: (j) =>
                  void updateState(j, { is_saved: false }, "Removed from saved jobs."),
                onExclude:
                  tab === "saved"
                    ? (j) =>
                        void updateState(
                          j,
                          { is_excluded: true, reason: "Excluded by user" },
                          "Job excluded."
                        )
                    : undefined,
                onRestore:
                  tab === "excluded"
                    ? (j) =>
                        void updateState(j, { is_excluded: false }, "Job restored.")
                    : undefined,
                onApply: (j) => void createApplication(j),
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}
