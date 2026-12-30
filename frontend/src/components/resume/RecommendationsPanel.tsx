"use client";

import { Badge } from "@/components/ui/Badge";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import type { RecommendationItem } from "@/lib/api";

const IMPORTANCE_TONE: Record<
  string,
  "danger" | "warning" | "info" | "neutral"
> = {
  critical: "danger",
  high: "danger",
  medium: "warning",
  low: "info",
};

const ORDER: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };

export function RecommendationsPanel({
  recommendations,
  loading,
}: {
  recommendations: RecommendationItem[];
  loading: boolean;
}) {
  const sorted = [...recommendations].sort(
    (a, b) => (ORDER[a.importance] ?? 3) - (ORDER[b.importance] ?? 3)
  );

  return (
    <Card>
      <CardHeader
        title="Improvement recommendations"
        description="Evidence-based actions — never suggests claiming skills you don't have"
      />
      <CardBody>
        {loading ? (
          <p className="flex items-center gap-2 text-sm text-ink-500">
            <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
            Loading recommendations…
          </p>
        ) : sorted.length === 0 ? (
          <EmptyState
            icon="sparkles"
            title="No recommendations yet"
            description="Run a quality or ATS analysis to generate prioritized improvements."
          />
        ) : (
          <ol className="space-y-3" data-testid="recommendation-list">
            {sorted.map((rec, i) => (
              <li
                key={`${rec.issue}-${i}`}
                className="rounded-xl border border-ink-200 p-3.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-sm font-medium text-ink-900">{rec.issue}</p>
                  <Badge tone={IMPORTANCE_TONE[rec.importance] ?? "neutral"}>
                    {rec.importance}
                  </Badge>
                </div>
                <p className="mt-1 text-xs leading-relaxed text-ink-600">{rec.explanation}</p>
                {rec.evidence ? (
                  <p className="mt-1.5 rounded-lg bg-ink-50 px-2.5 py-1.5 font-mono text-[11px] text-ink-600">
                    “{rec.evidence}”
                  </p>
                ) : null}
                <p className="mt-1.5 text-xs text-ink-700">
                  <span className="font-medium">Do this:</span> {rec.suggested_correction}
                </p>
                <p className="mt-0.5 text-[11px] text-ink-400">
                  Expected benefit: {rec.expected_benefit}
                  {rec.section ? ` · section: ${rec.section}` : ""}
                </p>
              </li>
            ))}
          </ol>
        )}
      </CardBody>
    </Card>
  );
}

export default RecommendationsPanel;
