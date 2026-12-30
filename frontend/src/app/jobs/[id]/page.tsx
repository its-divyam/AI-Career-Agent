"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody } from "@/components/ui/Card";
import { SelectField } from "@/components/ui/Field";
import { Icon } from "@/components/ui/Icon";
import { ProgressRing } from "@/components/ui/ProgressRing";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { formatSalary } from "@/lib/format";

interface Job {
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
}

interface Resume {
  resume_id: string;
  target_role: string;
  ats_score: number;
}

export default function JobDetailPage() {
  const router = useRouter();
  const params = useParams();
  const jobId = params.id as string;
  const toast = useToast();

  const [job, setJob] = useState<Job | null>(null);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [resumeId, setResumeId] = useState("");
  const [score, setScore] = useState<number | null>(null);
  const [gap, setGap] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [applying, setApplying] = useState(false);
  const [matching, setMatching] = useState(false);

  async function load() {
    try {
      const [jobData, resumesData] = await Promise.all([
        api.jobs.get(jobId),
        api.resume.list(),
      ]);
      setJob(jobData);
      setResumes(resumesData);
      if (resumesData.length > 0) setResumeId(resumesData[0].resume_id);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load job");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    void (async () => {
      await load();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId]);

  async function checkMatch() {
    if (!resumeId) return;
    setError("");
    setMatching(true);
    try {
      const res = await api.matches.run(resumeId, jobId);
      const m = res.matches[0];
      if (m) {
        setScore(m.match_score);
        setGap(m.skill_gap);
        toast.success(`Match score: ${m.match_score}%.`);
      } else {
        setScore(0);
        setGap([]);
      }
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Matching failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setMatching(false);
    }
  }

  async function apply() {
    if (!resumeId) return;
    setApplying(true);
    setError("");
    try {
      await api.applications.create(jobId, resumeId);
      toast.success("Application created as a draft.");
      router.push("/applications");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to apply";
      setError(msg);
      toast.error(msg);
    } finally {
      setApplying(false);
    }
  }

  if (loading) {
    return <PageSkeleton label="Loading job…" />;
  }

  if (error && !job) {
    return (
      <div className="mx-auto max-w-2xl space-y-4">
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
        >
          <Icon name="alert" size={15} className="mt-0.5 shrink-0" />
          {error}
        </div>
        <Link
          href="/jobs"
          className="inline-flex items-center gap-1 text-sm font-medium text-brand-600 hover:underline"
        >
          <Icon name="arrowLeft" size={14} />
          Back to jobs
        </Link>
      </div>
    );
  }

  const required = job?.structured_requirements?.skills ?? [];
  const salary = job
    ? formatSalary(job.salary_min, job.salary_max, job.salary_currency)
    : null;
  const initial = (job?.company ?? job?.title ?? "?").trim().charAt(0).toUpperCase();

  return (
    <div className="mx-auto max-w-3xl animate-fade-in space-y-6">
      <Link
        href="/jobs"
        className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-500 transition-colors hover:text-brand-600"
      >
        <Icon name="arrowLeft" size={14} />
        Back to jobs
      </Link>

      {/* Header */}
      <Card>
        <CardBody className="space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex min-w-0 items-start gap-4">
              <span
                aria-hidden="true"
                className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-500 text-lg font-semibold text-white"
              >
                {initial}
              </span>
              <div className="min-w-0">
                <h1 className="text-xl font-semibold tracking-tight text-ink-950 sm:text-2xl">
                  {job?.title}
                </h1>
                <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-500">
                  <span className="inline-flex items-center gap-1">
                    <Icon name="building" size={13} className="text-ink-400" />
                    {job?.company ?? "—"}
                  </span>
                  {job?.location && (
                    <span className="inline-flex items-center gap-1">
                      <Icon name="mapPin" size={13} className="text-ink-400" />
                      {job.location}
                    </span>
                  )}
                </p>
                <div className="mt-2.5 flex flex-wrap items-center gap-2">
                  {salary ? (
                    <Badge tone="success" dot>
                      {salary}
                    </Badge>
                  ) : (
                    <span className="text-xs text-ink-400">No salary data</span>
                  )}
                  {job?.source && <Badge tone="neutral">{job.source}</Badge>}
                </div>
              </div>
            </div>
            {score !== null && (
              <div className="text-center">
                <ProgressRing score={score} size={72} strokeWidth={5} label="Match score" />
                <p className="mt-1 text-[11px] font-medium uppercase tracking-wide text-ink-400">
                  match
                </p>
              </div>
            )}
          </div>

          {job?.raw_description && (
            <div className="border-t border-ink-100 pt-4">
              <h2 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
                Job description
              </h2>
              <p className="whitespace-pre-line text-sm leading-relaxed text-ink-700">
                {job.raw_description}
              </p>
            </div>
          )}

          {required.length > 0 && (
            <div className="border-t border-ink-100 pt-4">
              <h2 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-ink-400">
                Required skills
              </h2>
              <div className="flex flex-wrap gap-2">
                {required.map((s, i) =>
                  gap.includes(s) ? (
                    <Badge key={i} tone="danger" dot>
                      {s}
                    </Badge>
                  ) : (
                    <Badge key={i} tone="brand">
                      <Icon name="check" size={10} />
                      {s}
                    </Badge>
                  )
                )}
              </div>
              {gap.length > 0 && (
                <p className="mt-2 text-xs text-ink-500">
                  <span className="font-medium text-rose-600">{gap.length}</span> of{" "}
                  {required.length} required skills are missing from your matched
                  resume.
                </p>
              )}
            </div>
          )}
        </CardBody>
      </Card>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
        >
          <Icon name="alert" size={15} className="mt-0.5 shrink-0" />
          {error}
        </div>
      )}

      {resumes.length === 0 ? (
        <Card>
          <CardBody className="flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="flex items-center gap-2 text-sm text-ink-600">
              <Icon name="info" size={15} className="text-brand-500" />
              Upload a resume to check your match and apply.
            </p>
            <Link
              href="/upload"
              className="inline-flex items-center gap-1 text-sm font-medium text-brand-600 hover:underline"
            >
              Upload resume
              <Icon name="arrowRight" size={13} />
            </Link>
          </CardBody>
        </Card>
      ) : (
        <Card>
          <CardBody className="flex flex-col gap-4 md:flex-row md:items-end">
            <div className="flex-1">
              <SelectField
                label="Check match with resume"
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
            <div className="flex gap-2">
              <Button
                variant="secondary"
                onClick={checkMatch}
                loading={matching}
                disabled={!resumeId}
              >
                <Icon name="target" size={14} />
                Check match
              </Button>
              <Button onClick={apply} loading={applying} disabled={!resumeId}>
                <Icon name="arrowRight" size={14} />
                Apply
              </Button>
            </div>
          </CardBody>
        </Card>
      )}
    </div>
  );
}
