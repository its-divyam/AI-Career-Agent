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
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";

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

function formatSalary(job: Job | null): string | null {
  if (!job) return null;
  const { salary_min: min, salary_max: max, salary_currency: currency } = job;
  if (min == null && max == null) return null;
  const symbol = currency === "USD" ? "$" : "";
  const suffix = currency && currency !== "USD" ? ` ${currency}` : "";
  const fmt = (n: number) =>
    symbol + Math.round(n).toLocaleString("en-US") + suffix;
  if (min != null && max != null) return `${fmt(min)} – ${fmt(max)}`;
  return (min != null ? `From ${fmt(min)}` : `Up to ${fmt(max!)}`) as string;
}

function scoreTone(score: number) {
  if (score >= 70) return "text-emerald-600";
  if (score >= 40) return "text-amber-600";
  return "text-rose-600";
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
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
        >
          {error}
        </div>
        <Link href="/jobs" className="text-sm text-indigo-600 hover:underline">
          ← Back to Jobs
        </Link>
      </div>
    );
  }

  const required = job?.structured_requirements?.skills ?? [];
  const salary = formatSalary(job);

  return (
    <div className="mx-auto max-w-3xl animate-fade-in space-y-6">
      <Link href="/jobs" className="text-sm text-indigo-600 hover:underline">
        ← Back to Jobs
      </Link>

      <Card>
        <CardBody className="space-y-4">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <h1 className="text-2xl font-bold">{job?.title}</h1>
              <p className="text-gray-500">
                {job?.company}
                {job?.location ? ` · ${job.location}` : ""}
              </p>
              <p className="mt-1 text-sm">
                {salary ? (
                  <Badge tone="success">{salary}</Badge>
                ) : (
                  <span className="text-gray-400">No salary data</span>
                )}
              </p>
              {job?.source && (
                <p className="mt-2 text-xs uppercase tracking-wide text-gray-400">
                  Source: {job.source}
                </p>
              )}
            </div>
            {score !== null && (
              <div className="text-right">
                <p className={`text-3xl font-bold ${scoreTone(score)}`}>
                  {score}%
                </p>
                <p className="text-xs text-gray-500">match</p>
              </div>
            )}
          </div>

          {job?.raw_description && (
            <p className="whitespace-pre-line text-sm text-gray-600">
              {job.raw_description}
            </p>
          )}

          {required.length > 0 && (
            <div>
              <h2 className="mb-2 text-sm font-medium">Required skills</h2>
              <div className="flex flex-wrap gap-2">
                {required.map((s, i) => (
                  <Badge key={i} tone={gap.includes(s) ? "danger" : "brand"}>
                    {s}
                  </Badge>
                ))}
              </div>
            </div>
          )}
        </CardBody>
      </Card>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
        >
          {error}
        </div>
      )}

      {resumes.length === 0 ? (
        <Card>
          <CardBody className="flex flex-col items-start gap-3 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-gray-600">
              Upload a resume to check your match and apply.
            </p>
            <Link
              href="/upload"
              className="text-sm font-medium text-indigo-600 hover:underline"
            >
              Upload Resume →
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
                Check Match
              </Button>
              <Button onClick={apply} loading={applying} disabled={!resumeId}>
                Apply
              </Button>
            </div>
          </CardBody>
        </Card>
      )}
    </div>
  );
}
