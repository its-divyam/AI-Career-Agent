"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Button } from "@/components/ui/Button";
import { Card, CardBody } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";

interface Report {
  report_id: string;
  week_start: string;
  metrics: Record<string, unknown> | null;
  markdown: string;
  created_at: string | null;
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
  const [report, setReport] = useState<Report | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    void (async () => {
      const data = await api.reports.latest().catch(() => null);
      setReport(data);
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

  return (
    <div className="animate-fade-in space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Weekly Reports</h1>
          <p className="mt-1 text-sm text-gray-500">
            Generated automatically every Monday (Celery beat) — or on demand
            below.
          </p>
        </div>
        <Button onClick={generate} loading={generating}>
          {report ? "Regenerate this week" : "Generate report"}
        </Button>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
        >
          {error}
        </div>
      )}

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
    </div>
  );
}
