"use client";

import Link from "next/link";
import type { JobCard as JobCardData } from "@/lib/api";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import {
  classificationTone,
  eligibilityTone,
  formatDay,
  formatSalary,
  scoreColor,
} from "@/lib/format";

export interface JobCardActions {
  onSave?: (job: JobCardData) => void;
  onUnsave?: (job: JobCardData) => void;
  onExclude?: (job: JobCardData) => void;
  onRestore?: (job: JobCardData) => void;
  onApply?: (job: JobCardData) => void;
  busy?: boolean;
}

export function JobCardView({
  job,
  actions = {},
}: {
  job: JobCardData;
  actions?: JobCardActions;
}) {
  const salary = formatSalary(job.salary_min, job.salary_max, job.salary_currency);
  const score = job.suitability_score ?? job.match_score;
  return (
    <Card className="animate-fade-in">
      <div className="space-y-3 px-5 py-4 sm:px-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <Link
              href={`/jobs/${job.job_id}`}
              className="text-sm font-semibold text-gray-900 hover:text-indigo-600"
            >
              {job.title}
            </Link>
            <p className="mt-0.5 text-xs text-gray-500">
              {job.company ?? "—"}
              {job.location ? ` · ${job.location}` : ""}
              {job.work_mode ? ` · ${job.work_mode}` : ""}
              {salary ? ` · ${salary}` : ""}
            </p>
          </div>
          <div className="flex items-center gap-3">
            {score != null && (
              <span className={`text-lg font-bold ${scoreColor(score)}`}>
                {Math.round(score)}%
              </span>
            )}
            {job.priority_score != null && (
              <span className="text-xs text-gray-500">
                priority {Math.round(job.priority_score)}
              </span>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {job.classification && (
            <Badge tone={classificationTone(job.classification)}>
              {job.classification}
            </Badge>
          )}
          {job.eligibility_status && (
            <Badge tone={eligibilityTone(job.eligibility_status)}>
              {job.eligibility_status.replace(/_/g, " ")}
            </Badge>
          )}
          <Badge tone="neutral">{job.source}</Badge>
          {job.application_status && (
            <Badge tone="brand">application: {job.application_status}</Badge>
          )}
          {job.is_saved && <Badge tone="success">saved</Badge>}
          {job.is_excluded && <Badge tone="neutral">excluded</Badge>}
          {job.posted_at && (
            <span className="text-xs text-gray-400">
              posted {formatDay(job.posted_at)}
            </span>
          )}
          {job.expires_at && (
            <span className="text-xs text-amber-600">
              deadline {formatDay(job.expires_at)}
            </span>
          )}
        </div>

        {job.explanation && (
          <p className="text-sm text-gray-600">{job.explanation}</p>
        )}

        {job.match_reasons.length > 0 && (
          <ul className="list-inside list-disc space-y-0.5 text-xs text-gray-600">
            {job.match_reasons.slice(0, 3).map((reason, i) => (
              <li key={i}>{reason}</li>
            ))}
          </ul>
        )}

        {(job.matched_skills.length > 0 || job.skill_gaps.length > 0) && (
          <div className="flex flex-wrap gap-1.5">
            {job.matched_skills.slice(0, 6).map((skill) => (
              <Badge key={`m-${skill}`} tone="success">
                {skill}
              </Badge>
            ))}
            {job.skill_gaps.slice(0, 6).map((skill) => (
              <Badge key={`g-${skill}`} tone="danger">
                {skill}
              </Badge>
            ))}
          </div>
        )}

        {(actions.onSave ||
          actions.onUnsave ||
          actions.onExclude ||
          actions.onRestore ||
          actions.onApply) && (
          <div className="flex flex-wrap items-center gap-2 pt-1">
            {actions.onApply && !job.application_status && (
              <Button
                size="sm"
                onClick={() => actions.onApply?.(job)}
                disabled={actions.busy}
              >
                Create application
              </Button>
            )}
            {job.is_saved && actions.onUnsave ? (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => actions.onUnsave?.(job)}
                disabled={actions.busy}
              >
                Remove saved
              </Button>
            ) : (
              actions.onSave && (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => actions.onSave?.(job)}
                  disabled={actions.busy}
                >
                  Save job
                </Button>
              )
            )}
            {job.is_excluded && actions.onRestore ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => actions.onRestore?.(job)}
                disabled={actions.busy}
              >
                Restore
              </Button>
            ) : (
              actions.onExclude && (
                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => actions.onExclude?.(job)}
                  disabled={actions.busy}
                  className="hover:bg-rose-50 hover:text-rose-600"
                >
                  Exclude
                </Button>
              )
            )}
            {job.url && (
              <a
                href={job.url}
                target="_blank"
                rel="noopener noreferrer"
                className="ml-auto text-xs font-medium text-indigo-600 hover:underline"
              >
                Open original posting ↗
              </a>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
