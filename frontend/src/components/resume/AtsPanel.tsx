"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { SelectField } from "@/components/ui/Field";
import { Icon } from "@/components/ui/Icon";
import { ProgressRing } from "@/components/ui/ProgressRing";
import { api } from "@/lib/api";
import { useEffect, useState } from "react";

export interface AtsData {
  analysis_id: string;
  job_id: string | null;
  job_title: string | null;
  total: number;
  breakdown: {
    total: number;
    algorithm: string;
    categories: {
      category: string;
      label: string;
      weight: number;
      score: number;
      weighted: number;
      details: string[];
      warnings: string[];
    }[];
  };
  requirement_matches: {
    requirement: string;
    status: string;
    match_type: string;
    confidence: number;
    evidence_text: string | null;
    evidence_section: string | null;
    warnings: string[];
  }[];
  missing_required: string[];
  missing_preferred: string[];
  warnings: string[];
  algorithm: string;
  resume_version: number;
  created_at: string | null;
}

const STATUS_META: Record<
  string,
  { label: string; tone: "success" | "brand" | "warning" | "danger" | "neutral" }
> = {
  exact_match: { label: "Exact match", tone: "success" },
  strong_contextual_match: { label: "Strong contextual", tone: "brand" },
  partial_match: { label: "Partial match", tone: "warning" },
  missing: { label: "Missing", tone: "danger" },
  insufficient_evidence: { label: "Insufficient evidence", tone: "neutral" },
};

export interface JobOption {
  job_id: string;
  title: string;
  company: string | null;
}

export function AtsPanel({
  resumeId,
  jobs,
  analysis,
  loading,
  running,
  selectedJobId,
  onSelectJob,
  onRun,
  onAdhocJd,
}: {
  resumeId: string;
  jobs: JobOption[];
  analysis: AtsData | null;
  loading: boolean;
  running: boolean;
  selectedJobId: string;
  onSelectJob: (jobId: string) => void;
  onRun: () => void;
  onAdhocJd: (title: string, description: string) => void;
}) {
  const [showAdhoc, setShowAdhoc] = useState(false);
  const [adhocTitle, setAdhocTitle] = useState("");
  const [adhocDescription, setAdhocDescription] = useState("");

  function run() {
    if (selectedJobId === "adhoc") {
      if (!adhocDescription.trim()) return;
      onAdhocJd(adhocTitle.trim(), adhocDescription.trim());
    } else {
      onRun();
    }
  }

  const matched = (analysis?.requirement_matches ?? []).filter(
    (m) => m.status === "exact_match" || m.status === "strong_contextual_match"
  );
  const partial = (analysis?.requirement_matches ?? []).filter(
    (m) => m.status === "partial_match" || m.status === "insufficient_evidence"
  );
  const missing = (analysis?.requirement_matches ?? []).filter((m) => m.status === "missing");

  return (
    <Card>
      <CardHeader
        title="Job-specific ATS score"
        description="Compatibility of this resume with one job description — evidence shown per requirement"
      />
      <CardBody className="space-y-5">
        <div className="flex flex-wrap items-end gap-3">
          <div className="min-w-[260px] flex-1">
            <SelectField
              label="Job description"
              value={selectedJobId}
              onChange={(e) => {
                setShowAdhoc(e.target.value === "adhoc");
                onSelectJob(e.target.value);
              }}
            >
              <option value="">Select a job…</option>
              {jobs.map((j) => (
                <option key={j.job_id} value={j.job_id}>
                  {j.title} — {j.company ?? "unknown company"}
                </option>
              ))}
              <option value="adhoc">Paste a job description…</option>
            </SelectField>
          </div>
          <Button
            onClick={run}
            loading={running}
            disabled={!selectedJobId || (selectedJobId === "adhoc" && !adhocDescription.trim())}
          >
            <Icon name="target" size={14} />
            Analyze ATS match
          </Button>
        </div>

        {showAdhoc && (
          <div className="space-y-2 rounded-xl border border-ink-200 bg-ink-50/60 p-3">
            <input
              className="w-full rounded-lg border border-ink-200 px-3 py-2 text-sm"
              placeholder="Job title (optional)"
              value={adhocTitle}
              onChange={(e) => setAdhocTitle(e.target.value)}
              aria-label="Job title"
            />
            <textarea
              className="h-32 w-full rounded-lg border border-ink-200 px-3 py-2 text-sm"
              placeholder="Paste the job description here…"
              value={adhocDescription}
              onChange={(e) => setAdhocDescription(e.target.value)}
              aria-label="Job description"
            />
            <p className="text-[11px] text-ink-500">
              The description is analyzed locally; it is never sent to third parties.
            </p>
          </div>
        )}

        {loading && (
          <p className="flex items-center gap-2 text-sm text-ink-500">
            <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
            Loading analysis…
          </p>
        )}

        {!loading && !analysis && (
          <EmptyState
            icon="target"
            title="No ATS analysis yet"
            description="Pick a job (or paste a description) to see required-skill matches with evidence."
          />
        )}

        {!loading && analysis && (
          <div className="space-y-5" data-testid="ats-analysis">
            <div className="flex flex-wrap items-center gap-4">
              <ProgressRing score={analysis.total} size={64} label="Job-specific ATS score" />
              <div>
                <p className="tnum text-2xl font-semibold text-ink-900">
                  {analysis.total.toFixed(1)}
                  <span className="text-sm font-normal text-ink-400"> / 100</span>
                </p>
                <p className="text-xs text-ink-500">
                  {analysis.job_title ? `vs ${analysis.job_title}` : "vs pasted job description"} ·{" "}
                  {analysis.algorithm} · v{analysis.resume_version}
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <Badge tone="success">{matched.length} matched</Badge>
                <Badge tone="warning">{partial.length} partial</Badge>
                <Badge tone="danger">{missing.length} missing</Badge>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
              {analysis.breakdown.categories.map((c) => (
                <div key={c.category} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-ink-700">{c.label}</span>
                    <span className="tnum text-ink-500">
                      {c.weighted.toFixed(1)} / {c.weight.toFixed(0)}
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-ink-100">
                    <div
                      className={`h-full rounded-full ${
                        c.score >= 0.7
                          ? "bg-emerald-500"
                          : c.score >= 0.45
                            ? "bg-amber-500"
                            : "bg-rose-500"
                      }`}
                      style={{ width: `${Math.round(c.score * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>

            <div>
              <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
                Requirement evidence
              </h4>
              <ul className="space-y-2" data-testid="requirement-matches">
                {analysis.requirement_matches.map((m, i) => {
                  const meta = STATUS_META[m.status] ?? STATUS_META.missing;
                  return (
                    <li
                      key={`${m.requirement}-${i}`}
                      className="rounded-xl border border-ink-200 p-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-medium text-ink-900">
                          {m.requirement}
                        </span>
                        <Badge tone={meta.tone}>{meta.label}</Badge>
                      </div>
                      {m.evidence_text ? (
                        <p className="mt-1.5 rounded-lg bg-ink-50 px-2.5 py-1.5 font-mono text-[11px] leading-relaxed text-ink-600">
                          “{m.evidence_text}”
                          {m.evidence_section ? (
                            <span className="ml-1 font-sans text-ink-400">
                              — {m.evidence_section}
                            </span>
                          ) : null}
                        </p>
                      ) : (
                        <p className="mt-1.5 text-xs text-ink-400">No supporting evidence found</p>
                      )}
                      {m.warnings.map((w, j) => (
                        <p key={j} className="mt-1 text-[11px] text-amber-700">
                          {w}
                        </p>
                      ))}
                    </li>
                  );
                })}
              </ul>
            </div>

            {analysis.warnings.length > 0 && (
              <ul className="list-inside list-disc rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                {analysis.warnings.slice(0, 5).map((w, i) => (
                  <li key={i}>{w}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </CardBody>
    </Card>
  );
}

export default AtsPanel;
