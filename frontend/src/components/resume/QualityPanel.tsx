"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Icon } from "@/components/ui/Icon";
import { ProgressRing } from "@/components/ui/ProgressRing";
import { api, type RecommendationItem } from "@/lib/api";
import { useEffect, useState } from "react";

export interface QualityData {
  analysis_id: string;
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
  issues: {
    code: string;
    severity: string;
    field: string | null;
    message: string;
    suggestion: string | null;
  }[];
  recommendations: RecommendationItem[];
  algorithm: string;
  resume_version: number;
  created_at: string | null;
}

const SEVERITY_TONE: Record<string, "danger" | "warning" | "info" | "neutral"> = {
  critical: "danger",
  high: "danger",
  medium: "warning",
  low: "info",
  info: "neutral",
};

function scoreTone(score: number): "success" | "warning" | "danger" {
  if (score >= 70) return "success";
  if (score >= 45) return "warning";
  return "danger";
}

function CategoryRow({ category }: { category: QualityData["breakdown"]["categories"][number] }) {
  const pct = Math.round(category.score * 100);
  return (
    <div className="space-y-1" data-testid={`quality-category-${category.category}`}>
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-ink-700">{category.label}</span>
        <span className="tnum text-ink-500">
          {category.weighted.toFixed(1)} / {category.weight.toFixed(0)} pts
        </span>
      </div>
      <div
        className="h-1.5 overflow-hidden rounded-full bg-ink-100"
        role="progressbar"
        aria-valuenow={pct}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={`${category.label}: ${pct}%`}
      >
        <div
          className={`h-full rounded-full ${
            pct >= 70 ? "bg-emerald-500" : pct >= 45 ? "bg-amber-500" : "bg-rose-500"
          }`}
          style={{ width: `${pct}%` }}
        />
      </div>
      {category.details.length > 0 && (
        <ul className="list-inside list-disc text-[11px] text-ink-500">
          {category.details.slice(0, 3).map((d, i) => (
            <li key={i}>{d}</li>
          ))}
        </ul>
      )}
      {category.warnings.length > 0 && (
        <ul className="list-inside list-disc text-[11px] text-amber-700">
          {category.warnings.slice(0, 3).map((w, i) => (
            <li key={i}>{w}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function QualityPanel({
  resumeId,
  quality,
  loading,
  onRun,
  running,
  onError,
}: {
  resumeId: string;
  quality: QualityData | null;
  loading: boolean;
  onRun: () => void;
  running: boolean;
  onError?: (message: string) => void;
}) {
  if (loading) {
    return (
      <Card>
        <CardHeader
          title="Resume Quality Score"
          description="Job-independent evaluation of the resume itself"
        />
        <CardBody>
          <p className="flex items-center gap-2 text-sm text-ink-500">
            <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
            Loading quality analysis…
          </p>
        </CardBody>
      </Card>
    );
  }

  if (!quality) {
    return (
      <Card>
        <CardHeader
          title="Resume Quality Score"
          description="Job-independent evaluation of the resume itself"
        />
        <CardBody>
          <EmptyState
            icon="chart"
            title="No quality analysis yet"
            description="Run a quality analysis to score structure, skills, experience and formatting."
            action={
              <Button size="sm" onClick={onRun} loading={running}>
                <Icon name="refresh" size={13} />
                Analyze quality
              </Button>
            }
          />
        </CardBody>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader
        title="Resume Quality Score"
        description={`Job-independent · algorithm ${quality.algorithm} · version v${quality.resume_version}`}
        action={
          <Button size="sm" variant="secondary" onClick={onRun} loading={running}>
            <Icon name="refresh" size={13} />
            Reanalyze
          </Button>
        }
      />
      <CardBody className="space-y-5">
        <div className="flex flex-wrap items-center gap-4">
          <ProgressRing score={quality.total} size={64} label="Resume quality score" />
          <div>
            <p className="tnum text-2xl font-semibold text-ink-900">
              {quality.total.toFixed(1)}
              <span className="text-sm font-normal text-ink-400"> / 100</span>
            </p>
            <Badge tone={scoreTone(quality.total)}>
              {quality.total >= 70 ? "Strong resume" : quality.total >= 45 ? "Needs work" : "Weak resume"}
            </Badge>
          </div>
          {quality.issues.length > 0 && (
            <Badge tone="warning" dot>
              {quality.issues.length} validation issue
              {quality.issues.length === 1 ? "" : "s"}
            </Badge>
          )}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          {quality.breakdown.categories.map((c) => (
            <CategoryRow key={c.category} category={c} />
          ))}
        </div>

        {quality.issues.length > 0 && (
          <div>
            <h4 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
              Validation findings
            </h4>
            <ul className="space-y-1.5">
              {quality.issues.map((issue, i) => (
                <li
                  key={`${issue.code}-${i}`}
                  className="flex items-start gap-2 rounded-lg border border-ink-100 bg-ink-50/60 px-3 py-2 text-xs text-ink-700"
                >
                  <Badge tone={SEVERITY_TONE[issue.severity] ?? "neutral"}>
                    {issue.severity}
                  </Badge>
                  <span>
                    {issue.message}
                    {issue.suggestion ? (
                      <span className="block text-ink-500">Fix: {issue.suggestion}</span>
                    ) : null}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </CardBody>
    </Card>
  );
}

export default QualityPanel;
