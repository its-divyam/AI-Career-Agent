"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";

interface Report {
  report_id: string;
  week_start: string;
  metrics: Record<string, unknown> | null;
  markdown: string;
  created_at: string | null;
}

function MetricCard({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="bg-white p-4 rounded-xl shadow-sm border">
      <p className="text-xs text-gray-500">{label}</p>
      <p className="text-2xl font-bold mt-1">{String(value ?? "—")}</p>
    </div>
  );
}

export default function ReportsPage() {
  const router = useRouter();
  const [report, setReport] = useState<Report | null>(null);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function load() {
    setLoading(true);
    try {
      setReport(await api.reports.latest());
    } catch {
      setReport(null);
    } finally {
      setLoading(false);
    }
  }

  async function generate() {
    setGenerating(true);
    setError("");
    try {
      setReport(await api.reports.generate());
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Generation failed");
    } finally {
      setGenerating(false);
    }
  }

  if (loading) {
    return (
      <div className="text-center py-16">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500 border-t-transparent rounded-full mx-auto mb-4" />
        <p className="text-gray-500">Loading reports...</p>
      </div>
    );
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
    <div className="space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold">Weekly Reports</h1>
          <p className="text-sm text-gray-500 mt-1">
            Generated automatically every Monday (Celery beat) — or on demand below.
          </p>
        </div>
        <button
          onClick={generate}
          disabled={generating}
          className="bg-indigo-600 text-white px-4 py-2 rounded-lg text-sm font-medium hover:bg-indigo-700 disabled:opacity-50"
        >
          {generating ? "Generating..." : report ? "Regenerate this week" : "Generate report"}
        </button>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-xl p-4 text-red-700 text-sm">
          {error}
        </div>
      )}

      {!report ? (
        <div className="bg-white p-12 rounded-xl shadow-sm border text-center">
          <p className="text-gray-500">
            No report yet for this week. Click <strong>Generate report</strong> to create one now.
          </p>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <MetricCard label="Resumes" value={metrics.resumes ?? 0} />
            <MetricCard label="Skill-gap analyses" value={metrics.skill_gap_analyses ?? 0} />
            <MetricCard label="Matches" value={metrics.matches ?? 0} />
            <MetricCard
              label="Avg match score"
              value={metrics.avg_match_score != null ? `${metrics.avg_match_score}%` : "—"}
            />
            <MetricCard label="Applications" value={metrics.applications_total ?? 0} />
            <MetricCard label="Drafted" value={byStatus.drafted ?? 0} />
            <MetricCard label="Approved" value={byStatus.approved ?? 0} />
            <MetricCard label="Applied" value={byStatus.applied ?? 0} />
          </div>

          <div className="bg-white p-6 rounded-xl shadow-sm border">
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-semibold">Report — week of {report.week_start}</h2>
              <span className="text-xs text-gray-400">generated {report.created_at ?? ""}</span>
            </div>
            <pre className="text-sm whitespace-pre-wrap font-sans text-gray-700">
              {report.markdown}
            </pre>
          </div>
        </>
      )}
    </div>
  );
}
