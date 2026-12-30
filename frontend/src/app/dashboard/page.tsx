"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { PageSkeleton } from "@/components/ui/Skeleton";

interface Resume {
  resume_id: string;
  target_role: string;
  ats_score: number;
  version: number;
  created_at: string | null;
}

interface SkillGap {
  id: string;
  resume_id: string;
  target_role: string;
  have: string[];
  missing: string[];
  created_at: string | null;
}

function atsTone(score: number | null) {
  if ((score ?? 0) >= 70) return "text-emerald-600";
  if ((score ?? 0) >= 50) return "text-amber-600";
  return "text-rose-600";
}

type Overview = Awaited<ReturnType<typeof api.dashboard.overview>>;

export default function DashboardPage() {
  const router = useRouter();
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [skillGaps, setSkillGaps] = useState<SkillGap[]>([]);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [loading, setLoading] = useState(true);

  async function loadData() {
    try {
      const dashboardApi = (
        api as unknown as {
          dashboard?: { overview?: () => Promise<Overview> };
        }
      ).dashboard;
      const [resumesData, gapsData, overviewData] = await Promise.all([
        api.resume.list(),
        api.skillGap.list(),
        dashboardApi?.overview
          ? dashboardApi.overview().catch(() => null)
          : Promise.resolve(null),
      ]);
      setResumes(resumesData);
      setSkillGaps(gapsData);
      setOverview(overviewData);
    } catch {
      // silently fail — the empty states below still render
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
      await loadData();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function formatDate(iso: string | null) {
    if (!iso) return "—";
    return new Date(iso).toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function getBestAts() {
    if (resumes.length === 0) return "—";
    return Math.max(...resumes.map((r) => r.ats_score ?? 0));
  }

  if (loading) {
    return <PageSkeleton label="Loading dashboard…" />;
  }

  const counts = overview?.counts;
  const classification = overview?.match_classification ?? {};
  const appsByStatus = overview?.applications_by_status ?? {};
  const submittedCount =
    (appsByStatus.applied ?? 0) +
    (appsByStatus.interview ?? 0) +
    (appsByStatus.assessment ?? 0) +
    (appsByStatus.offer ?? 0);
  const latestDiscovery = overview?.latest_discovery ?? null;
  const discoveryStats = (latestDiscovery?.stats ?? {}) as Record<string, number>;

  return (
    <div className="animate-fade-in space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Dashboard</h1>
          <p className="mt-1 text-sm text-gray-500">
            Your resumes, skill gaps, and progress at a glance.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link
            href="/jobs/recommended"
            className="inline-flex items-center rounded-lg border border-indigo-200 bg-white px-4 py-2 text-sm font-medium text-indigo-700 shadow-sm transition-colors hover:bg-indigo-50"
          >
            Recommended Jobs
          </Link>
          <Link
            href="/upload"
            className="inline-flex items-center rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-indigo-700"
          >
            + Upload Resume
          </Link>
        </div>
      </div>

      {overview && (
        <>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-6">
            {[
              {
                label: "New jobs today",
                value: discoveryStats.jobs_inserted ?? 0,
                color: "text-indigo-600",
              },
              {
                label: "Excellent matches",
                value: classification.excellent ?? 0,
                color: "text-emerald-600",
              },
              {
                label: "Strong matches",
                value: classification.strong ?? 0,
                color: "text-emerald-700",
              },
              {
                label: "Awaiting review",
                value: counts?.pending_reviews ?? 0,
                color: "text-amber-600",
              },
              {
                label: "Applications submitted",
                value: submittedCount,
                color: "text-indigo-700",
              },
              {
                label: "Upcoming deadlines",
                value: overview.upcoming_deadlines.length,
                color: "text-rose-600",
              },
            ].map((stat) => (
              <div
                key={stat.label}
                className="rounded-xl border border-gray-200 bg-white p-4 text-center shadow-sm"
              >
                <p className={`text-2xl font-bold ${stat.color}`}>{stat.value}</p>
                <p className="mt-1 text-xs text-gray-500">{stat.label}</p>
              </div>
            ))}
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader
                title="Top opportunities"
                action={
                  <Link
                    href="/jobs/recommended"
                    className="text-xs font-medium text-indigo-600 hover:underline"
                  >
                    View all →
                  </Link>
                }
              />
              {overview.top_opportunities.length === 0 ? (
                <EmptyState
                  icon="🔍"
                  title="No ranked opportunities yet"
                  description="Run job discovery or matching to see your best-fit roles here."
                />
              ) : (
                <ul className="divide-y">
                  {overview.top_opportunities.map((job) => (
                    <li key={job.job_id} className="px-5 py-3 sm:px-6">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <Link
                            href={`/jobs/${job.job_id}`}
                            className="text-sm font-medium hover:text-indigo-600"
                          >
                            {job.title}
                          </Link>
                          <p className="text-xs text-gray-500">
                            {job.company ?? "—"}
                            {job.location ? ` · ${job.location}` : ""}
                          </p>
                        </div>
                        <div className="text-right">
                          <p className="text-sm font-bold text-indigo-700">
                            {job.suitability_score != null
                              ? `${Math.round(job.suitability_score)}%`
                              : "—"}
                          </p>
                          {job.classification && (
                            <p className="text-[11px] text-gray-500">
                              {job.classification}
                            </p>
                          )}
                        </div>
                      </div>
                      {job.main_reasons.length > 0 && (
                        <p className="mt-1 text-xs text-gray-500">
                          {job.main_reasons[0]}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card>
              <CardHeader
                title="Daily discovery summary"
                action={
                  <Link
                    href="/jobs"
                    className="text-xs font-medium text-indigo-600 hover:underline"
                  >
                    Discover →
                  </Link>
                }
              />
              {!latestDiscovery ? (
                <EmptyState
                  icon="🛰️"
                  title="No discovery run yet"
                  description="Run discovery from the Jobs page or wait for the daily schedule."
                />
              ) : (
                <div className="space-y-3 px-5 py-4 text-sm sm:px-6">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      tone={
                        latestDiscovery.status === "completed"
                          ? "success"
                          : latestDiscovery.status === "failed"
                            ? "danger"
                            : "warning"
                      }
                    >
                      {latestDiscovery.status}
                    </Badge>
                    <span className="text-xs text-gray-500">
                      {latestDiscovery.trigger} ·{" "}
                      {formatDate(latestDiscovery.finished_at ?? latestDiscovery.started_at)}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                    {[
                      ["Fetched", discoveryStats.jobs_fetched ?? 0],
                      ["Inserted", discoveryStats.jobs_inserted ?? 0],
                      ["Duplicates", discoveryStats.jobs_duplicates ?? 0],
                      ["Matches", discoveryStats.matches_created ?? 0],
                    ].map(([label, value]) => (
                      <div key={String(label)} className="rounded-lg bg-gray-50 p-2 text-center">
                        <p className="text-base font-semibold">{String(value)}</p>
                        <p className="text-gray-500">{label}</p>
                      </div>
                    ))}
                  </div>
                  {latestDiscovery.error && (
                    <p className="text-xs text-rose-600">{latestDiscovery.error}</p>
                  )}
                </div>
              )}
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader
                title={`Awaiting review (${counts?.pending_reviews ?? 0})`}
                action={
                  <Link
                    href="/applications"
                    className="text-xs font-medium text-indigo-600 hover:underline"
                  >
                    Review →
                  </Link>
                }
              />
              {overview.pending_review_items.length === 0 ? (
                <p className="px-5 py-4 text-sm text-gray-500 sm:px-6">
                  Nothing waiting for your approval.
                </p>
              ) : (
                <ul className="divide-y">
                  {overview.pending_review_items.map((item) => (
                    <li
                      key={item.application_id}
                      className="flex items-center justify-between gap-3 px-5 py-3 sm:px-6"
                    >
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{item.job_title}</p>
                        <p className="text-xs text-gray-500">{item.company ?? "—"}</p>
                      </div>
                      <Badge tone="warning">{item.status}</Badge>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card>
              <CardHeader title="Upcoming deadlines & interviews" />
              {overview.upcoming_deadlines.length === 0 &&
              overview.upcoming_interviews.length === 0 &&
              overview.upcoming_followups.length === 0 ? (
                <p className="px-5 py-4 text-sm text-gray-500 sm:px-6">
                  No deadlines, interviews, or follow-ups in the next 30 days.
                </p>
              ) : (
                <ul className="divide-y text-sm">
                  {overview.upcoming_deadlines.map((d) => (
                    <li key={`d-${d.job_id}`} className="flex justify-between gap-3 px-5 py-2.5 sm:px-6">
                      <span>
                        <Badge tone="warning">deadline</Badge> {d.title}
                      </span>
                      <span className="text-xs text-gray-500">{formatDate(d.expires_at)}</span>
                    </li>
                  ))}
                  {overview.upcoming_interviews.map((i) => (
                    <li key={`i-${i.application_id}`} className="flex justify-between gap-3 px-5 py-2.5 sm:px-6">
                      <span>
                        <Badge tone="brand">interview</Badge> {i.job_title}
                      </span>
                      <span className="text-xs text-gray-500">{formatDate(i.interview_at)}</span>
                    </li>
                  ))}
                  {overview.upcoming_followups.map((f) => (
                    <li key={`f-${f.application_id}`} className="flex justify-between gap-3 px-5 py-2.5 sm:px-6">
                      <span>
                        <Badge tone="neutral">follow-up</Badge> {f.job_title}
                      </span>
                      <span className="text-xs text-gray-500">{formatDate(f.follow_up_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          {(overview.recent_notifications.length > 0 ||
            overview.source_issues.length > 0) && (
            <div className="grid gap-6 lg:grid-cols-2">
              <Card>
                <CardHeader title="Recent activity" />
                {overview.recent_notifications.length === 0 ? (
                  <p className="px-5 py-4 text-sm text-gray-500 sm:px-6">
                    No recent notifications.
                  </p>
                ) : (
                  <ul className="divide-y">
                    {overview.recent_notifications.map((n) => (
                      <li key={n.notification_id} className="px-5 py-3 sm:px-6">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-sm font-medium">{n.title}</p>
                          {!n.is_read && <Badge tone="brand">new</Badge>}
                        </div>
                        <p className="mt-0.5 text-xs text-gray-500">{n.body}</p>
                        <p className="mt-0.5 text-[11px] text-gray-400">
                          {formatDate(n.created_at)}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              <Card>
                <CardHeader title="Source issues" />
                {overview.source_issues.length === 0 ? (
                  <p className="px-5 py-4 text-sm text-gray-500 sm:px-6">
                    All job sources are healthy.
                  </p>
                ) : (
                  <ul className="divide-y">
                    {overview.source_issues.map((issue) => (
                      <li key={issue.source} className="px-5 py-3 text-sm sm:px-6">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium">{issue.source}</span>
                          <Badge tone="danger">
                            {issue.error_count} error{issue.error_count === 1 ? "" : "s"}
                          </Badge>
                        </div>
                        <p className="mt-1 text-xs text-rose-600">
                          {issue.last_error || "Last run failed"}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>
          )}
        </>
      )}

      {/* Stats */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {[
          { label: "Resumes Uploaded", value: resumes.length, color: "text-indigo-600" },
          { label: "Skill Gaps Analyzed", value: skillGaps.length, color: "text-emerald-600" },
          { label: "Best ATS Score", value: getBestAts(), color: "text-amber-600" },
          {
            label: "Total Gaps Found",
            value: skillGaps.reduce((sum, g) => sum + (g.missing?.length ?? 0), 0),
            color: "text-rose-600",
          },
        ].map((stat) => (
          <div
            key={stat.label}
            className="rounded-xl border border-gray-200 bg-white p-5 text-center shadow-sm transition-shadow hover:shadow-md sm:p-6"
          >
            <p className={`text-3xl font-bold ${stat.color}`}>{stat.value}</p>
            <p className="mt-1 text-xs text-gray-500 sm:text-sm">{stat.label}</p>
          </div>
        ))}
      </div>

      {/* Resumes */}
      <Card>
        <CardHeader title="Resumes" />
        {resumes.length === 0 ? (
          <EmptyState
            icon="📄"
            title="No resumes uploaded yet"
            description="Upload a PDF or DOCX to get an ATS score and skill breakdown."
            action={
              <Link
                href="/upload"
                className="text-sm font-medium text-indigo-600 hover:underline"
              >
                Upload your first resume →
              </Link>
            }
          />
        ) : (
          <>
            {/* Mobile cards */}
            <ul className="divide-y md:hidden">
              {resumes.map((r) => (
                <li key={r.resume_id} className="px-5 py-4">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="text-sm font-medium text-gray-900">
                        {r.target_role}
                      </p>
                      <p className="mt-0.5 text-xs text-gray-500">
                        {formatDate(r.created_at)}
                      </p>
                    </div>
                    <span className={`text-sm font-semibold ${atsTone(r.ats_score)}`}>
                      {r.ats_score ?? "—"}/100
                    </span>
                  </div>
                  <Link
                    href={`/skill-gap?resume_id=${r.resume_id}&role=${encodeURIComponent(r.target_role)}`}
                    className="mt-2 inline-block text-xs font-medium text-indigo-600 hover:underline"
                  >
                    Analyze Skills →
                  </Link>
                </li>
              ))}
            </ul>
            {/* Desktop table */}
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full">
                <thead className="border-b bg-gray-50">
                  <tr>
                    {["Target Role", "ATS Score", "Uploaded", "Actions"].map((h) => (
                      <th
                        key={h}
                        scope="col"
                        className="px-6 py-3 text-left text-sm font-medium text-gray-500"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {resumes.map((r) => (
                    <tr key={r.resume_id} className="transition-colors hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm">{r.target_role}</td>
                      <td className="px-6 py-3">
                        <span className={`text-sm font-medium ${atsTone(r.ats_score)}`}>
                          {r.ats_score ?? "—"}/100
                        </span>
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-500">
                        {formatDate(r.created_at)}
                      </td>
                      <td className="px-6 py-3">
                        <Link
                          href={`/skill-gap?resume_id=${r.resume_id}&role=${encodeURIComponent(r.target_role)}`}
                          className="text-sm font-medium text-indigo-600 hover:underline"
                        >
                          Analyze Skills
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>

      {/* Skill gaps */}
      <Card>
        <CardHeader title="Recent Skill Gap Analyses" />
        {skillGaps.length === 0 ? (
          <EmptyState
            icon="🎯"
            title="No skill gap analyses yet"
            description="Upload a resume, then analyze it against your target role."
          />
        ) : (
          <ul className="divide-y">
            {skillGaps.map((gap) => (
              <li key={gap.id} className="px-5 py-4 transition-colors hover:bg-gray-50 sm:px-6">
                <div className="mb-2 flex items-center justify-between gap-3">
                  <span className="text-sm font-medium">{gap.target_role}</span>
                  <span className="text-xs text-gray-400">
                    {formatDate(gap.created_at)}
                  </span>
                </div>
                <div className="flex gap-4 text-xs">
                  <span className="text-emerald-600">
                    {gap.have?.length ?? 0} skills matched
                  </span>
                  <span className="text-rose-600">
                    {gap.missing?.length ?? 0} gaps found
                  </span>
                </div>
                {gap.missing && gap.missing.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {gap.missing.slice(0, 5).map((skill, i) => (
                      <Badge key={i} tone="danger">
                        {skill}
                      </Badge>
                    ))}
                    {gap.missing.length > 5 && (
                      <span className="text-xs text-gray-400">
                        +{gap.missing.length - 5} more
                      </span>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
