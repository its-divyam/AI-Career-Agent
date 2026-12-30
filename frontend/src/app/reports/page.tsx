"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { AnalyticsData } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { SelectField } from "@/components/ui/Field";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { AnalyticsPanel } from "@/components/AnalyticsPanel";

interface Report {
  report_id: string;
  week_start: string;
  metrics: Record<string, unknown> | null;
  markdown: string;
  created_at: string | null;
}

interface DailyReport {
  report_id: string;
  report_date: string;
  metrics: Record<string, unknown> | null;
  markdown?: string;
  created_at: string | null;
  updated_at: string | null;
}

function MetricCard({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4 text-center shadow-sm transition-shadow hover:shadow-md">
      <p className="text-2xl font-bold">{String(value ?? "—")}</p>
      <p className="mt-1 text-xs text-gray-500">{label}</p>
    </div>
  );
}

export default function ReportsPage() {
  const router = useRouter();
  const toast = useToast();
  const [tab, setTab] = useState<"weekly" | "daily" | "analytics">("weekly");
  const [report, setReport] = useState<Report | null>(null);
  const [daily, setDaily] = useState<DailyReport | null>(null);
  const [dailyList, setDailyList] = useState<DailyReport[]>([]);
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [analyticsDays, setAnalyticsDays] = useState(30);
  const [analyticsLoading, setAnalyticsLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [generatingDaily, setGeneratingDaily] = useState(false);
  const [error, setError] = useState("");

  const loadAnalytics = useCallback(async (days: number) => {
    setAnalyticsLoading(true);
    try {
      setAnalytics(await api.reports.analytics(days));
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load analytics");
    } finally {
      setAnalyticsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    void (async () => {
      const [weeklyData, dailyLatest, dailyHistory, analyticsData] = await Promise.all([
        api.reports.latest().catch(() => null),
        api.reports.dailyLatest().catch(() => null),
        api.reports.dailyList().catch(() => []),
        api.reports.analytics(30).catch(() => null),
      ]);
      setReport(weeklyData);
      setDaily(dailyLatest);
      setDailyList(dailyHistory);
      setAnalytics(analyticsData);
      setLoading(false);
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function generate() {
    setGenerating(true);
    setError("");
    try {
      setReport(await api.reports.generate());
      toast.success("Report generated.");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Generation failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setGenerating(false);
    }
  }

  async function generateDaily() {
    setGeneratingDaily(true);
    setError("");
    try {
      const created = await api.reports.dailyGenerate();
      setDaily(created);
      setDailyList(await api.reports.dailyList().catch(() => dailyList));
      toast.success("Daily report generated.");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Generation failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setGeneratingDaily(false);
    }
  }

  async function openDaily(ref: string) {
    setError("");
    try {
      setDaily(await api.reports.dailyGet(ref));
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to load report";
      setError(msg);
      toast.error(msg);
    }
  }

  if (loading) {
    return <PageSkeleton label="Loading reports…" />;
  }

  const metrics = (report?.metrics ?? {}) as {
    resumes?: number;
    skill_gap_analyses?: number;
    matches?: number;
    avg_match_score?: number | null;
    applications_total?: number;
    applications_by_status?: Record<string, number>;
    jobs_in_catalog?: number;
  };
  const byStatus = metrics.applications_by_status ?? {};
  const dailyMetrics = (daily?.metrics ?? {}) as Record<string, unknown>;

  return (
    <div className="animate-fade-in space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Reports &amp; Analytics</h1>
          <p className="mt-1 text-sm text-gray-500">
            Daily job-hunting summaries, weekly progress reports (automatic
            Mondays) and analytics from your persisted activity.
          </p>
        </div>
        {tab === "weekly" && (
          <Button onClick={generate} loading={generating}>
            {report ? "Regenerate this week" : "Generate report"}
          </Button>
        )}
        {tab === "daily" && (
          <Button onClick={generateDaily} loading={generatingDaily}>
            {daily ? "Regenerate today" : "Generate daily report"}
          </Button>
        )}
      </div>

      <div
        role="tablist"
        aria-label="Reports sections"
        className="flex w-fit gap-1 rounded-lg border border-gray-200 bg-white p-1"
      >
        {(
          [
            ["weekly", "Weekly Reports"],
            ["daily", "Daily Reports"],
            ["analytics", "Analytics"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={`rounded-md px-3 py-1.5 text-sm ${
              tab === key
                ? "bg-indigo-50 font-medium text-indigo-700"
                : "text-gray-600 hover:bg-gray-50"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
        >
          {error}
        </div>
      )}

      {tab === "weekly" && (
        <>
          {!report ? (
            <Card>
              <EmptyState
                icon="📊"
                title="No report yet for this week"
                description="Click Generate report to create one now, or wait for the Monday schedule."
              />
            </Card>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                <MetricCard label="Resumes" value={metrics.resumes ?? 0} />
                <MetricCard
                  label="Skill-gap analyses"
                  value={metrics.skill_gap_analyses ?? 0}
                />
                <MetricCard label="Matches" value={metrics.matches ?? 0} />
                <MetricCard
                  label="Avg match score"
                  value={
                    metrics.avg_match_score != null
                      ? `${metrics.avg_match_score}%`
                      : "—"
                  }
                />
                <MetricCard
                  label="Applications"
                  value={metrics.applications_total ?? 0}
                />
                <MetricCard label="Drafted" value={byStatus.drafted ?? 0} />
                <MetricCard label="Approved" value={byStatus.approved ?? 0} />
                <MetricCard label="Applied" value={byStatus.applied ?? 0} />
              </div>

              <Card>
                <CardBody>
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <h2 className="font-semibold">
                      Report — week of {report.week_start}
                    </h2>
                    <span className="text-xs text-gray-400">
                      generated {report.created_at ?? ""}
                    </span>
                  </div>
                  <pre className="whitespace-pre-wrap font-sans text-sm text-gray-700">
                    {report.markdown}
                  </pre>
                </CardBody>
              </Card>
            </>
          )}
        </>
      )}

      {tab === "daily" && (
        <>
          {!daily ? (
            <Card>
              <EmptyState
                icon="🗓️"
                title="No daily report yet"
                description="Click Generate daily report to create today's summary now, or wait for the daily schedule."
              />
            </Card>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
                <MetricCard
                  label="Jobs discovered"
                  value={dailyMetrics.jobs_discovered ?? 0}
                />
                <MetricCard
                  label="Matches created"
                  value={dailyMetrics.matches_created ?? 0}
                />
                <MetricCard
                  label="Applications submitted"
                  value={dailyMetrics.applications_submitted ?? 0}
                />
                <MetricCard
                  label="Pending reviews"
                  value={dailyMetrics.pending_reviews ?? 0}
                />
              </div>
              <Card>
                <CardBody>
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                    <h2 className="font-semibold">Report — {daily.report_date}</h2>
                    <span className="text-xs text-gray-400">
                      updated {daily.updated_at ?? daily.created_at ?? ""}
                    </span>
                  </div>
                  <pre className="whitespace-pre-wrap font-sans text-sm text-gray-700">
                    {daily.markdown ?? "Loading markdown…"}
                  </pre>
                </CardBody>
              </Card>
            </>
          )}

          <Card>
            <CardHeader title="Daily report history" />
            {dailyList.length === 0 ? (
              <p className="px-5 py-4 text-sm text-gray-500 sm:px-6">
                No daily reports generated yet.
              </p>
            ) : (
              <ul className="divide-y">
                {dailyList.map((item) => (
                  <li
                    key={item.report_id}
                    className="flex items-center justify-between gap-3 px-5 py-3 text-sm sm:px-6"
                  >
                    <span>{item.report_date}</span>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => void openDaily(item.report_date)}
                    >
                      View
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}

      {tab === "analytics" && (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-48">
              <SelectField
                label="Time range"
                value={String(analyticsDays)}
                onChange={(e) => {
                  const days = Number(e.target.value);
                  setAnalyticsDays(days);
                  void loadAnalytics(days);
                }}
              >
                <option value="7">Last 7 days</option>
                <option value="30">Last 30 days</option>
                <option value="90">Last 90 days</option>
                <option value="365">Last 365 days</option>
              </SelectField>
            </div>
            {analytics && (
              <p className="pb-2 text-xs text-gray-500">
                {analytics.range.start_date} → {analytics.range.end_date}
              </p>
            )}
          </div>
          {analyticsLoading && !analytics ? (
            <p className="text-sm text-gray-500">Loading analytics…</p>
          ) : analytics ? (
            <AnalyticsPanel data={analytics} />
          ) : (
            <Card>
              <EmptyState
                icon="📈"
                title="No analytics available"
                description="Analytics will appear once you have discovery runs, matches and applications."
              />
            </Card>
          )}
        </>
      )}
    </div>
  );
}
