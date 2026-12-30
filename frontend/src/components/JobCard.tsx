"use client";

import Link from "next/link";
import type { JobCard as JobCardData } from "@/lib/api";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { Icon } from "@/components/ui/Icon";
import { ProgressRing } from "@/components/ui/ProgressRing";
import {
  classificationTone,
  eligibilityTone,
  formatDay,
  formatSalary,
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
  const hasActions = Boolean(
    actions.onSave || actions.onUnsave || actions.onExclude || actions.onRestore || actions.onApply
  );

  return (
    <Card className="animate-fade-in transition-shadow hover:shadow-[0_6px_20px_rgba(16,24,40,0.08)]">
      <div className="space-y-3.5 px-5 py-4 sm:px-6">
        {/* Header */}
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <Link
                href={`/jobs/${job.job_id}`}
                className="text-[15px] font-semibold text-ink-900 hover:text-brand-600"
              >
                {job.title}
              </Link>
              {job.classification && (
                <Badge tone={classificationTone(job.classification)} dot>
                  {job.classification}
                </Badge>
              )}
            </div>
            <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-500">
              <span className="inline-flex items-center gap-1">
                <Icon name="building" size={12} className="text-ink-400" />
                {job.company ?? "—"}
              </span>
              {job.location && (
                <span className="inline-flex items-center gap-1">
                  <Icon name="mapPin" size={12} className="text-ink-400" />
                  {job.location}
                  {job.work_mode ? ` · ${job.work_mode}` : ""}
                </span>
              )}
              {salary && (
                <span className="inline-flex items-center gap-1 font-medium text-ink-600">
                  <Icon name="wallet" size={12} className="text-ink-400" />
                  {salary}
                </span>
              )}
              {job.posted_at && (
                <span className="inline-flex items-center gap-1">
                  <Icon name="clock" size={12} className="text-ink-400" />
                  posted {formatDay(job.posted_at)}
                </span>
              )}
            </p>
          </div>
          <div className="flex flex-col items-center gap-1">
            <ProgressRing score={score} size={52} label={`Suitability for ${job.title}`} />
            {job.priority_score != null && (
              <span className="tnum text-[10px] font-medium text-ink-400">
                priority {Math.round(job.priority_score)}
              </span>
            )}
          </div>
        </div>

        {/* Status chips */}
        <div className="flex flex-wrap items-center gap-1.5">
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
          {job.expires_at && (
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-amber-600">
              <Icon name="clock" size={11} />
              deadline {formatDay(job.expires_at)}
            </span>
          )}
        </div>

        {job.explanation && (
          <p className="text-sm leading-relaxed text-ink-600">{job.explanation}</p>
        )}

        {job.match_reasons.length > 0 && (
          <ul className="space-y-1 text-xs text-ink-500">
            {job.match_reasons.slice(0, 3).map((reason, i) => (
              <li key={i} className="flex items-start gap-1.5">
                <Icon name="check" size={12} className="mt-0.5 shrink-0 text-emerald-500" />
                {reason}
              </li>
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

        {/* Actions */}
        {hasActions && (
          <div className="flex flex-wrap items-center gap-2 border-t border-ink-100 pt-3">
            {actions.onApply && !job.application_status && (
              <Button size="sm" onClick={() => actions.onApply?.(job)} disabled={actions.busy}>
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
                className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline"
              >
                Open original posting
                <Icon name="external" size={12} />
              </a>
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
