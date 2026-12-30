"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { PageHeader } from "@/components/ui/PageHeader";
import { ProgressRing } from "@/components/ui/ProgressRing";
import { StatCard } from "@/components/ui/StatCard";
import { Icon, type IconName } from "@/components/ui/Icon";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { formatDate } from "@/lib/format";
import clsx from "clsx";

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

function atsToneClass(score: number | null) {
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

  const kpis: { label: string; value: number; icon: IconName; tone: "brand" | "success" | "warning" | "danger" | "info" }[] = [
    { label: "New jobs today", value: discoveryStats.jobs_inserted ?? 0, icon: "radar", tone: "brand" },
    { label: "Excellent matches", value: classification.excellent ?? 0, icon: "target", tone: "success" },
    { label: "Strong matches", value: classification.strong ?? 0, icon: "trendingUp", tone: "info" },
    { label: "Awaiting review", value: counts?.pending_reviews ?? 0, icon: "clock", tone: "warning" },
    { label: "Applications submitted", value: submittedCount, icon: "briefcase", tone: "brand" },
    { label: "Upcoming deadlines", value: overview?.upcoming_deadlines.length ?? 0, icon: "calendar", tone: "danger" },
  ];

  return (
    <div className="animate-fade-in space-y-7">
      <PageHeader
        title="Dashboard"
        description="Your resumes, skill gaps, and job-hunt progress at a glance."
        actions={
          <>
            <Link
              href="/jobs/recommended"
              className="inline-flex items-center gap-1.5 rounded-lg border border-ink-300 bg-white px-4 py-2 text-sm font-medium text-ink-700 shadow-sm transition-colors hover:bg-ink-50"
            >
              <Icon name="target" size={15} />
              Recommended jobs
            </Link>
            <Link
              href="/upload"
              className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-brand-700"
            >
              <Icon name="plus" size={15} />
              Upload resume
            </Link>
          </>
        }
      />

      {overview && (
        <>
          {/* KPI row */}
          <div className="grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-3 xl:grid-cols-6">
            {kpis.map((kpi) => (
              <StatCard
                key={kpi.label}
                label={kpi.label}
                value={kpi.value}
                icon={kpi.icon}
                tone={kpi.tone}
              />
            ))}
          </div>

          {/* Opportunities + discovery */}
          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <CardHeader
                title="Top opportunities"
                description="Best-fit roles from your latest matching run"
                action={
                  <Link
                    href="/jobs/recommended"
                    className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline"
                  >
                    View all
                    <Icon name="chevronRight" size={12} />
                  </Link>
                }
              />
              {overview.top_opportunities.length === 0 ? (
                <EmptyState
                  icon="search"
                  title="No ranked opportunities yet"
                  description="Run job discovery or matching to see your best-fit roles here."
                />
              ) : (
                <ul className="divide-y divide-ink-100">
                  {overview.top_opportunities.map((job) => (
                    <li key={job.job_id} className="flex items-start gap-4 px-5 py-4 sm:px-6">
                      <ProgressRing score={job.suitability_score} size={46} label={`Suitability for ${job.title}`} />
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <Link
                            href={`/jobs/${job.job_id}`}
                            className="truncate text-sm font-semibold text-ink-900 hover:text-brand-600"
                          >
                            {job.title}
                          </Link>
                          {job.classification && (
                            <Badge tone={job.classification.toLowerCase().includes("excellent") ? "success" : "brand"}>
                              {job.classification}
                            </Badge>
                          )}
                        </div>
                        <p className="mt-0.5 flex items-center gap-1 text-xs text-ink-500">
                          <Icon name="building" size={12} className="text-ink-400" />
                          {job.company ?? "—"}
                          {job.location ? ` · ${job.location}` : ""}
                        </p>
                        {job.main_reasons.length > 0 && (
                          <p className="mt-1.5 line-clamp-1 text-xs text-ink-500">
                            {job.main_reasons[0]}
                          </p>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card>
              <CardHeader
                title="Daily discovery summary"
                description="Latest automated run across your enabled sources"
                action={
                  <Link
                    href="/jobs"
                    className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline"
                  >
                    Discover
                    <Icon name="chevronRight" size={12} />
                  </Link>
                }
              />
              {!latestDiscovery ? (
                <EmptyState
                  icon="radar"
                  title="No discovery run yet"
                  description="Run discovery from the Jobs page or wait for the daily schedule."
                />
              ) : (
                <CardBody className="space-y-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      dot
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
                    <span className="text-xs text-ink-500">
                      {latestDiscovery.trigger} ·{" "}
                      {formatDate(latestDiscovery.finished_at ?? latestDiscovery.started_at)}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {(
                      [
                        ["Fetched", discoveryStats.jobs_fetched ?? 0],
                        ["Inserted", discoveryStats.jobs_inserted ?? 0],
                        ["Duplicates", discoveryStats.jobs_duplicates ?? 0],
                        ["Matches", discoveryStats.matches_created ?? 0],
                      ] as [string, number][]
                    ).map(([label, value]) => (
                      <div key={label} className="rounded-xl bg-ink-50 p-3 text-center ring-1 ring-inset ring-ink-100">
                        <p className="tnum text-lg font-semibold text-ink-900">{value}</p>
                        <p className="text-[11px] font-medium text-ink-500">{label}</p>
                      </div>
                    ))}
                  </div>
                  {latestDiscovery.error && (
                    <p className="flex items-center gap-1.5 text-xs text-rose-600">
                      <Icon name="alert" size={13} />
                      {latestDiscovery.error}
                    </p>
                  )}
                </CardBody>
              )}
            </Card>
          </div>

          {/* Review queue + calendar */}
          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <CardHeader
                title={`Awaiting review (${counts?.pending_reviews ?? 0})`}
                description="Applications waiting for your approval"
                action={
                  <Link
                    href="/applications"
                    className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline"
                  >
                    Review
                    <Icon name="chevronRight" size={12} />
                  </Link>
                }
              />
              {overview.pending_review_items.length === 0 ? (
                <EmptyState
                  icon="checkCircle"
                  title="All clear"
                  description="Nothing waiting for your approval right now."
                />
              ) : (
                <ul className="divide-y divide-ink-100">
                  {overview.pending_review_items.map((item) => (
                    <li key={item.application_id} className="flex items-center justify-between gap-3 px-5 py-3.5 sm:px-6">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium text-ink-900">{item.job_title}</p>
                        <p className="text-xs text-ink-500">{item.company ?? "—"}</p>
                      </div>
                      <Badge tone="warning" dot>
                        {item.status}
                      </Badge>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card>
              <CardHeader
                title="Upcoming deadlines & interviews"
                description="Next 30 days across deadlines, interviews and follow-ups"
              />
              {overview.upcoming_deadlines.length === 0 &&
              overview.upcoming_interviews.length === 0 &&
              overview.upcoming_followups.length === 0 ? (
                <EmptyState
                  icon="calendar"
                  title="Nothing scheduled"
                  description="No deadlines, interviews, or follow-ups in the next 30 days."
                />
              ) : (
                <ul className="divide-y divide-ink-100 text-sm">
                  {overview.upcoming_deadlines.map((d) => (
                    <li key={`d-${d.job_id}`} className="flex items-center justify-between gap-3 px-5 py-3 sm:px-6">
                      <span className="flex min-w-0 items-center gap-2">
                        <Badge tone="warning">deadline</Badge>
                        <span className="truncate">{d.title}</span>
                      </span>
                      <span className="shrink-0 text-xs text-ink-500">{formatDate(d.expires_at)}</span>
                    </li>
                  ))}
                  {overview.upcoming_interviews.map((i) => (
                    <li key={`i-${i.application_id}`} className="flex items-center justify-between gap-3 px-5 py-3 sm:px-6">
                      <span className="flex min-w-0 items-center gap-2">
                        <Badge tone="brand">interview</Badge>
                        <span className="truncate">{i.job_title}</span>
                      </span>
                      <span className="shrink-0 text-xs text-ink-500">{formatDate(i.interview_at)}</span>
                    </li>
                  ))}
                  {overview.upcoming_followups.map((f) => (
                    <li key={`f-${f.application_id}`} className="flex items-center justify-between gap-3 px-5 py-3 sm:px-6">
                      <span className="flex min-w-0 items-center gap-2">
                        <Badge tone="neutral">follow-up</Badge>
                        <span className="truncate">{f.job_title}</span>
                      </span>
                      <span className="shrink-0 text-xs text-ink-500">{formatDate(f.follow_up_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>

          {(overview.recent_notifications.length > 0 ||
            overview.source_issues.length > 0) && (
            <div className="grid gap-5 lg:grid-cols-2">
              <Card>
                <CardHeader title="Recent activity" />
                {overview.recent_notifications.length === 0 ? (
                  <p className="px-5 py-4 text-sm text-ink-500 sm:px-6">No recent notifications.</p>
                ) : (
                  <ul className="divide-y divide-ink-100">
                    {overview.recent_notifications.map((n) => (
                      <li key={n.notification_id} className="px-5 py-3.5 sm:px-6">
                        <div className="flex items-center justify-between gap-2">
                          <p className="text-sm font-medium text-ink-900">{n.title}</p>
                          {!n.is_read && <Badge tone="brand">new</Badge>}
                        </div>
                        <p className="mt-0.5 text-xs text-ink-500">{n.body}</p>
                        <p className="mt-0.5 text-[11px] text-ink-400">{formatDate(n.created_at)}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
              <Card>
                <CardHeader title="Source issues" />
                {overview.source_issues.length === 0 ? (
                  <p className="px-5 py-4 text-sm text-ink-500 sm:px-6">
                    All job sources are healthy.
                  </p>
                ) : (
                  <ul className="divide-y divide-ink-100">
                    {overview.source_issues.map((issue) => (
                      <li key={issue.source} className="px-5 py-3.5 text-sm sm:px-6">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-ink-900">{issue.source}</span>
                          <Badge tone="danger">
                            {issue.error_count} error{issue.error_count === 1 ? "" : "s"}
                          </Badge>
                        </div>
                        <p className="mt-1 flex items-start gap-1.5 text-xs text-rose-600">
                          <Icon name="alert" size={12} className="mt-0.5 shrink-0" />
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

      {/* Legacy workspace stats — render even without the overview API */}
      <div className="grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-4">
        <StatCard label="Resumes Uploaded" value={resumes.length} icon="fileText" tone="brand" />
        <StatCard label="Skill Gaps Analyzed" value={skillGaps.length} icon="crosshair" tone="success" />
        <StatCard label="Best ATS Score" value={getBestAts()} icon="shield" tone="warning" />
        <StatCard
          label="Total Gaps Found"
          value={skillGaps.reduce((sum, g) => sum + (g.missing?.length ?? 0), 0)}
          icon="alert"
          tone="danger"
        />
      </div>

      {/* Resumes */}
      <Card>
        <CardHeader
          title="Resumes"
          description="Parsed versions with ATS scores"
          action={
            <Link
              href="/upload"
              className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline"
            >
              <Icon name="plus" size={12} />
              Upload
            </Link>
          }
        />
        {resumes.length === 0 ? (
          <EmptyState
            icon="fileText"
            title="No resumes uploaded yet"
            description="Upload a PDF or DOCX to get an ATS score and skill breakdown."
            action={
              <Link
                href="/upload"
                className="text-sm font-medium text-brand-600 hover:underline"
              >
                Upload your first resume →
              </Link>
            }
          />
        ) : (
          <>
            {/* Mobile cards */}
            <ul className="divide-y divide-ink-100 md:hidden">
              {resumes.map((r) => (
                <li key={r.resume_id} className="flex items-start justify-between gap-3 px-5 py-4">
                  <div>
                    <p className="text-sm font-medium text-ink-900">{r.target_role}</p>
                    <p className="mt-0.5 text-xs text-ink-500">{formatDate(r.created_at)}</p>
                    <Link
                      href={`/skill-gap?resume_id=${r.resume_id}&role=${encodeURIComponent(r.target_role)}`}
                      className="mt-2 inline-block text-xs font-medium text-brand-600 hover:underline"
                    >
                      Analyze skills →
                    </Link>
                  </div>
                  <span className={clsx("tnum text-sm font-semibold", atsToneClass(r.ats_score))}>
                    {r.ats_score ?? "—"}/100
                  </span>
                </li>
              ))}
            </ul>
            {/* Desktop table */}
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-ink-100 bg-ink-50/60">
                    {["Target role", "ATS score", "Uploaded", ""].map((h, i) => (
                      <th
                        key={i}
                        scope="col"
                        className="px-6 py-2.5 text-left text-[11px] font-semibold uppercase tracking-wider text-ink-500"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-ink-100">
                  {resumes.map((r) => (
                    <tr key={r.resume_id} className="transition-colors hover:bg-ink-50/60">
                      <td className="px-6 py-3.5 text-sm font-medium text-ink-900">{r.target_role}</td>
                      <td className="px-6 py-3.5">
                        <span className={clsx("tnum text-sm font-semibold", atsToneClass(r.ats_score))}>
                          {r.ats_score ?? "—"}/100
                        </span>
                      </td>
                      <td className="px-6 py-3.5 text-sm text-ink-500">{formatDate(r.created_at)}</td>
                      <td className="px-6 py-3.5 text-right">
                        <Link
                          href={`/skill-gap?resume_id=${r.resume_id}&role=${encodeURIComponent(r.target_role)}`}
                          className="text-sm font-medium text-brand-600 hover:underline"
                        >
                          Analyze skills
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
        <CardHeader title="Recent skill gap analyses" description="What you have versus what your target roles need" />
        {skillGaps.length === 0 ? (
          <EmptyState
            icon="crosshair"
            title="No skill gap analyses yet"
            description="Upload a resume, then analyze it against your target role."
          />
        ) : (
          <ul className="divide-y divide-ink-100">
            {skillGaps.map((gap) => (
              <li key={gap.id} className="px-5 py-4 transition-colors hover:bg-ink-50/60 sm:px-6">
                <div className="mb-2 flex items-center justify-between gap-3">
                  <span className="text-sm font-medium text-ink-900">{gap.target_role}</span>
                  <span className="text-xs text-ink-400">{formatDate(gap.created_at)}</span>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <Badge tone="success">{gap.have?.length ?? 0} skills matched</Badge>
                  <Badge tone="danger">{gap.missing?.length ?? 0} gaps found</Badge>
                  <Link
                    href={`/skill-gap?resume_id=${gap.resume_id}&role=${encodeURIComponent(gap.target_role)}`}
                    className="ml-auto text-xs font-medium text-brand-600 hover:underline"
                  >
                    Open analysis →
                  </Link>
                </div>
                {gap.missing && gap.missing.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {gap.missing.slice(0, 5).map((skill, i) => (
                      <Badge key={i} tone="danger">
                        {skill}
                      </Badge>
                    ))}
                    {gap.missing.length > 5 && (
                      <span className="text-xs text-ink-400">+{gap.missing.length - 5} more</span>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      {/* Quick actions */}
      <Card>
        <CardHeader title="Continue where you left off" />
        <CardBody className="grid gap-3 sm:grid-cols-3">
          {(
            [
              { href: "/jobs/recommended", icon: "target", title: "Recommended jobs", text: "Ranked matches with explanations" },
              { href: "/resume-studio", icon: "layers", title: "Resume Studio", text: "Preview variants and download documents" },
              { href: "/reports", icon: "chart", title: "Reports", text: "Daily digests and weekly progress" },
            ] as { href: string; icon: IconName; title: string; text: string }[]
          ).map((action) => (
            <Link
              key={action.href}
              href={action.href}
              className="group flex items-start gap-3 rounded-xl border border-ink-200 p-4 transition-colors hover:border-brand-200 hover:bg-brand-50/40"
            >
              <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-ink-100 text-ink-600 transition-colors group-hover:bg-brand-100 group-hover:text-brand-700">
                <Icon name={action.icon} size={16} />
              </span>
              <span>
                <span className="block text-sm font-medium text-ink-900">{action.title}</span>
                <span className="mt-0.5 block text-xs text-ink-500">{action.text}</span>
              </span>
              <Icon
                name="chevronRight"
                size={14}
                className="ml-auto mt-1 shrink-0 text-ink-300 transition-transform group-hover:translate-x-0.5 group-hover:text-brand-500"
              />
            </Link>
          ))}
        </CardBody>
      </Card>
    </div>
  );
}
