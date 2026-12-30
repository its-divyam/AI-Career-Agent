"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { DiscoveryRunSummary } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { SelectField, TextField } from "@/components/ui/Field";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { ProgressRing } from "@/components/ui/ProgressRing";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { JobImportPanel } from "@/components/JobImportPanel";
import { formatDate } from "@/lib/format";
import clsx from "clsx";

interface Job {
  job_id: string;
  source: string;
  title: string;
  company: string | null;
  location: string | null;
}

interface Resume {
  resume_id: string;
  target_role: string;
  ats_score: number;
}

interface Match {
  job_id: string;
  title: string;
  company: string | null;
  match_score: number;
  match_reasons: string[];
  skill_gap: string[];
}

interface ExternalJob {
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
}

function extSalary(j: ExternalJob): string | null {
  if (j.salary_min == null && j.salary_max == null) return null;
  const fmt = (n: number) => Math.round(n).toLocaleString("en-US");
  if (j.salary_min != null && j.salary_max != null) {
    return `${fmt(j.salary_min)}-${fmt(j.salary_max)}${j.salary_currency ? ` ${j.salary_currency}` : ""}`;
  }
  return `${j.salary_min != null ? "From " + fmt(j.salary_min) : "Up to " + fmt(j.salary_max!)}${j.salary_currency ? ` ${j.salary_currency}` : ""}`;
}

export default function JobsPage() {
  const router = useRouter();
  const toast = useToast();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [resumeId, setResumeId] = useState("");
  const [matches, setMatches] = useState<Match[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [matching, setMatching] = useState(false);
  const [error, setError] = useState("");
  const [extKeywords, setExtKeywords] = useState("");
  const [extLocation, setExtLocation] = useState("");
  const [extSource, setExtSource] = useState("");
  const [extResults, setExtResults] = useState<ExternalJob[] | null>(null);
  const [extErrors, setExtErrors] = useState<Record<string, string>>({});
  const [extSearching, setExtSearching] = useState(false);
  const [importing, setImporting] = useState<string | null>(null);
  const [latestRun, setLatestRun] = useState<DiscoveryRunSummary | null>(null);
  const [discovering, setDiscovering] = useState(false);

  async function load() {
    try {
      const [jobsData, resumesData, matchesData, latest] = await Promise.all([
        api.jobs.list(),
        api.resume.list(),
        api.matches.list().catch(() => []),
        api.discovery.latest().catch(() => null),
      ]);
      setJobs(jobsData);
      setResumes(resumesData);
      setLatestRun(latest);
      if (resumesData.length > 0) setResumeId(resumesData[0].resume_id);
      if (matchesData.length > 0) {
        setMatches(
          matchesData.map((m) => ({
            job_id: m.job_id,
            title: m.title,
            company: m.company,
            match_score: m.match_score,
            match_reasons: m.match_reasons,
            skill_gap: m.skill_gap,
          }))
        );
      }
    } catch {
      // silently fail — empty states render
    } finally {
      setLoading(false);
    }
  }

  async function runDiscovery() {
    setDiscovering(true);
    setError("");
    try {
      const res = await api.discovery.run();
      const stats = (res.stats ?? {}) as Record<string, number>;
      toast.success(
        res.skipped
          ? "Discovery already completed for today."
          : `Discovery finished: ${stats.jobs_inserted ?? 0} new jobs, ${stats.matches_created ?? 0} matches.`
      );
      await load();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Discovery failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setDiscovering(false);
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
  }, []);

  async function runMatching() {
    if (!resumeId) return;
    setMatching(true);
    setError("");
    try {
      const res = await api.matches.run(resumeId);
      setMatches(res.matches);
      toast.success(`Found ${res.matches.length} matches.`);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Matching failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setMatching(false);
    }
  }

  async function apply(jobId: string) {
    if (!resumeId) return;
    setError("");
    try {
      await api.applications.create(jobId, resumeId);
      toast.success("Application created as a draft.");
      router.push("/applications");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to create application";
      setError(msg);
      toast.error(msg);
    }
  }

  async function searchExternal() {
    setExtSearching(true);
    setError("");
    setExtErrors({});
    try {
      const res = await api.jobs.searchExternal({
        keywords: extKeywords,
        location: extLocation,
        sources: extSource ? [extSource] : undefined,
        limit: 10,
      });
      setExtResults(res.results);
      setExtErrors(res.errors);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "External search failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setExtSearching(false);
    }
  }

  async function importExternal(job: ExternalJob) {
    const key = `${job.source}:${job.external_id}`;
    setImporting(key);
    setError("");
    try {
      await api.jobs.importExternal({
        source: job.source,
        external_id: job.external_id,
        title: job.title,
        company: job.company,
        location: job.location,
        description: job.description,
        salary_min: job.salary_min,
        salary_max: job.salary_max,
        salary_currency: job.salary_currency,
        url: job.url,
        posted_at: job.posted_at,
      });
      toast.success(`Imported “${job.title}”.`);
      await load();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Import failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setImporting(null);
    }
  }

  if (loading) {
    return <PageSkeleton label="Loading jobs…" />;
  }

  return (
    <div className="animate-fade-in space-y-6">
      <PageHeader
        title="Job discovery"
        description="Match your resume against your catalog or search live job boards."
        actions={
          <>
            <Link
              href="/jobs/recommended"
              className="inline-flex items-center gap-1.5 rounded-lg border border-brand-200 bg-brand-50 px-3.5 py-2 text-sm font-medium text-brand-700 transition-colors hover:bg-brand-100"
            >
              <Icon name="target" size={14} />
              Recommended
            </Link>
            <Link
              href="/jobs/saved"
              className="inline-flex items-center gap-1.5 rounded-lg border border-ink-300 bg-white px-3.5 py-2 text-sm font-medium text-ink-700 shadow-sm transition-colors hover:bg-ink-50"
            >
              <Icon name="bookmark" size={14} />
              Saved
            </Link>
          </>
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

      {/* Discovery */}
      <Card>
        <CardHeader
          title="Daily job discovery"
          description="Fetches from your enabled free sources, deduplicates, checks eligibility and ranks matches. Runs automatically every day."
          action={
            <Button
              size="sm"
              onClick={runDiscovery}
              loading={discovering}
              disabled={discovering}
            >
              <Icon name="play" size={13} />
              {discovering ? "Running discovery…" : "Run discovery now"}
            </Button>
          }
        />
        <CardBody>
          {latestRun ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge
                  dot
                  tone={
                    latestRun.status === "completed"
                      ? "success"
                      : latestRun.status === "failed"
                        ? "danger"
                        : "warning"
                  }
                >
                  {latestRun.status}
                </Badge>
                <span className="text-xs text-ink-500">
                  {latestRun.trigger} run · {formatDate(latestRun.finished_at ?? latestRun.started_at)}
                </span>
              </div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                {(
                  [
                    ["Fetched", Number(latestRun.stats?.jobs_fetched ?? 0)],
                    ["Inserted", Number(latestRun.stats?.jobs_inserted ?? 0)],
                    ["Duplicates", Number(latestRun.stats?.jobs_duplicates ?? 0)],
                    ["Matches", Number(latestRun.stats?.matches_created ?? 0)],
                  ] as [string, number][]
                ).map(([label, value]) => (
                  <div key={label} className="rounded-xl bg-ink-50 p-3 text-center ring-1 ring-inset ring-ink-100">
                    <p className="tnum text-lg font-semibold text-ink-900">{value}</p>
                    <p className="text-[11px] font-medium text-ink-500">{label}</p>
                  </div>
                ))}
              </div>
              {latestRun.error && (
                <p className="flex items-center gap-1.5 text-xs text-rose-600">
                  <Icon name="alert" size={12} />
                  {latestRun.error}
                </p>
              )}
            </div>
          ) : (
            <p className="text-sm text-ink-500">
              No discovery runs yet. Run discovery now or wait for the daily
              schedule (default 07:00 Asia/Kolkata).
            </p>
          )}
        </CardBody>
      </Card>

      {/* Matching */}
      {resumes.length === 0 ? (
        <Card>
          <EmptyState
            icon="fileText"
            title="Upload a resume to start matching"
            description="Matching uses your parsed skills, so a resume is required first."
            action={
              <Link
                href="/upload"
                className="text-sm font-medium text-brand-600 hover:underline"
              >
                Upload resume →
              </Link>
            }
          />
        </Card>
      ) : (
        <Card>
          <CardBody className="flex flex-col gap-4 md:flex-row md:items-end">
            <div className="flex-1">
              <SelectField
                label="Match using resume"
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
            <Button onClick={runMatching} disabled={!resumeId} loading={matching}>
              <Icon name="zap" size={14} />
              {matching ? "Matching…" : "Run matching"}
            </Button>
          </CardBody>
        </Card>
      )}

      {/* Matches */}
      {matches && (
        <Card>
          <CardHeader title="Your matches" description="Ranked against the selected resume" />
          {matches.length === 0 ? (
            <EmptyState
              icon="search"
              title="No matches yet"
              description="Run matching above to rank your catalog against this resume."
            />
          ) : (
            <ul className="divide-y divide-ink-100">
              {matches.map((m) => (
                <li key={m.job_id} className="flex items-start gap-4 px-5 py-4 transition-colors hover:bg-ink-50/60 sm:px-6">
                  <ProgressRing score={m.match_score} size={44} label={`Match score for ${m.title}`} />
                  <div className="min-w-0 flex-1">
                    <Link
                      href={`/jobs/${m.job_id}`}
                      className="text-sm font-semibold text-ink-900 hover:text-brand-600"
                    >
                      {m.title}
                    </Link>
                    <p className="text-xs text-ink-500">{m.company}</p>
                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      {m.skill_gap.slice(0, 4).map((s, i) => (
                        <Badge key={i} tone="danger">
                          {s}
                        </Badge>
                      ))}
                      {m.match_reasons[0] && (
                        <span className="hidden truncate text-xs text-ink-400 sm:inline">
                          {m.match_reasons[0]}
                        </span>
                      )}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => apply(m.job_id)}
                    className="shrink-0"
                  >
                    Apply
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      {/* External search */}
      <Card>
        <CardHeader
          title="Find jobs online"
          description="Search Remotive, Arbeitnow and RemoteOK — free live sources. Import results into your catalog to match and apply."
        />
        <CardBody className="space-y-4">
          <div className="grid gap-3 md:grid-cols-4">
            <TextField
              label="Keywords"
              value={extKeywords}
              onChange={(e) => setExtKeywords(e.target.value)}
              placeholder="e.g. python"
            />
            <TextField
              label="Location"
              value={extLocation}
              onChange={(e) => setExtLocation(e.target.value)}
              placeholder="Optional"
            />
            <SelectField
              label="Source"
              value={extSource}
              onChange={(e) => setExtSource(e.target.value)}
            >
              <option value="">All sources</option>
              <option value="remotive">Remotive</option>
              <option value="arbeitnow">Arbeitnow</option>
              <option value="remoteok">RemoteOK</option>
              <option value="adzuna">Adzuna (requires API keys)</option>
            </SelectField>
            <div className="flex items-end">
              <Button onClick={searchExternal} loading={extSearching} className="w-full">
                <Icon name="search" size={14} />
                {extSearching ? "Searching…" : "Search"}
              </Button>
            </div>
          </div>
          {Object.keys(extErrors).length > 0 && (
            <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-700">
              Partial failures:{" "}
              {Object.entries(extErrors)
                .map(([src, msg]) => `${src} (${msg})`)
                .join(", ")}
            </p>
          )}
          {extResults && extResults.length === 0 && (
            <p className="text-sm text-ink-500">No external results. Try different keywords.</p>
          )}
          {extResults && extResults.length > 0 && (
            <ul className="divide-y divide-ink-100 border-t border-ink-100">
              {extResults.map((j) => {
                const key = `${j.source}:${j.external_id}`;
                return (
                  <li key={key} className="flex items-start justify-between gap-4 py-3.5">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-ink-900">{j.title}</p>
                      <p className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-ink-500">
                        <span>{j.company ?? "—"}</span>
                        <span aria-hidden="true">·</span>
                        <span>{j.location ?? "Remote"}</span>
                        {extSalary(j) && (
                          <span className="font-medium text-emerald-700">{extSalary(j)}</span>
                        )}
                        <Badge tone="neutral">{j.source}</Badge>
                      </p>
                      {j.description && (
                        <p className="mt-1 line-clamp-2 text-xs text-ink-400">
                          {j.description.slice(0, 160)}
                        </p>
                      )}
                    </div>
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() => importExternal(j)}
                      loading={importing === key}
                      className="shrink-0"
                    >
                      {importing === key ? "Importing…" : "Import"}
                    </Button>
                  </li>
                );
              })}
            </ul>
          )}
        </CardBody>
      </Card>

      <JobImportPanel onImported={() => void load()} />

      {/* Catalog */}
      <Card>
        <CardHeader title={`All jobs (${jobs.length})`} description="Everything currently in your catalog" />
        {jobs.length === 0 ? (
          <EmptyState
            icon="briefcase"
            title="No jobs ingested yet"
            description="Search the live sources above and import a posting to get started."
          />
        ) : (
          <>
            <ul className="divide-y divide-ink-100 md:hidden">
              {jobs.map((j) => (
                <li key={j.job_id} className="px-5 py-3">
                  <Link
                    href={`/jobs/${j.job_id}`}
                    className="text-sm font-medium text-brand-600 hover:underline"
                  >
                    {j.title}
                  </Link>
                  <p className="text-xs text-ink-500">
                    {j.company ?? "—"} · {j.location ?? "—"}
                  </p>
                </li>
              ))}
            </ul>
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-ink-100 bg-ink-50/60">
                    {["Title", "Company", "Location"].map((h) => (
                      <th
                        key={h}
                        scope="col"
                        className="px-6 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-ink-500"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-ink-100">
                  {jobs.map((j) => (
                    <tr key={j.job_id} className="transition-colors hover:bg-ink-50/60">
                      <td className="px-6 py-3 text-sm">
                        <Link
                          href={`/jobs/${j.job_id}`}
                          className="font-medium text-brand-600 hover:underline"
                        >
                          {j.title}
                        </Link>
                      </td>
                      <td className="px-6 py-3 text-sm text-ink-700">{j.company ?? "—"}</td>
                      <td className={clsx("px-6 py-3 text-sm text-ink-500")}>{j.location ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
