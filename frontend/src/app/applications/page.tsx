"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { useTaskPoll } from "@/lib/useTask";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { ApplicationReviewPanel } from "@/components/ApplicationReviewPanel";
import { statusTone } from "@/lib/format";
import clsx from "clsx";

const EXTRA_TRANSITIONS: Record<string, string[]> = {
  discovered: ["shortlisted", "drafted", "withdrawn", "archived"],
  shortlisted: ["drafted", "discovered", "withdrawn", "archived"],
  drafted: ["approved", "needs_review", "withdrawn", "archived"],
  needs_review: ["drafted", "approved", "withdrawn", "archived"],
  approved: ["applied", "withdrawn", "archived"],
  applied: ["assessment", "interview", "rejected", "withdrawn", "archived"],
  assessment: ["interview", "offer", "rejected", "withdrawn", "archived"],
  interview: ["offer", "rejected", "withdrawn", "archived"],
  offer: ["rejected", "withdrawn", "archived"],
  rejected: ["archived", "withdrawn"],
  withdrawn: ["shortlisted", "archived"],
  archived: ["withdrawn", "shortlisted"],
};

interface Application {
  application_id: string;
  status: string;
  draft_resume: Record<string, unknown> | null;
  draft_cover_letter: string | null;
  job_id: string;
  job_title: string;
  company: string | null;
  created_at: string | null;
  allowed_next_statuses?: string[] | null;
}

const NEXT_STATUS: Record<string, { label: string; to: string; variant: "primary" | "success" } | null> = {
  drafted: { label: "Approve", to: "approved", variant: "primary" },
  approved: { label: "Mark Applied", to: "applied", variant: "success" },
  applied: null,
  withdrawn: null,
};

const PIPELINE_STAGES = [
  { key: "drafted", label: "Drafted" },
  { key: "approved", label: "Approved" },
  { key: "applied", label: "Applied" },
  { key: "interview", label: "Interview" },
  { key: "offer", label: "Offer" },
] as const;

export default function ApplicationsPage() {
  const router = useRouter();
  const toast = useToast();
  const [apps, setApps] = useState<Application[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [reviewId, setReviewId] = useState<string | null>(null);
  const [statusMenuId, setStatusMenuId] = useState<string | null>(null);
  const [draftingId, setDraftingId] = useState<string | null>(null);
  const draftTask = useTaskPoll();

  async function load() {
    try {
      setApps(await api.applications.list());
    } catch {
      // silently fail — empty state renders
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
      await load();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (draftTask.state.status === "success") {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- task result is an external event
      setDraftingId(null);
      toast.success("Draft generated — review it before approving.");
      load().then(() => {
        const appId = (draftTask.state as { result?: { application_id?: string } }).result
          ?.application_id;
        if (appId) setExpandedId(appId);
      });
      draftTask.reset();
    } else if (draftTask.state.status === "error") {
      setError(draftTask.state.error);
      setDraftingId(null);
      draftTask.reset();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draftTask.state]);

  async function setStatus(id: string, status: string) {
    setError("");
    try {
      await api.applications.update(id, { status });
      toast.success(`Application marked ${status}.`);
      await load();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Update failed";
      setError(msg);
      toast.error(msg);
    }
  }

  async function generateDraft(id: string) {
    setError("");
    setDraftingId(id);
    await draftTask.start(() => api.applications.draft(id));
  }

  if (loading) {
    return <PageSkeleton label="Loading applications…" />;
  }

  const stageCounts = Object.fromEntries(
    PIPELINE_STAGES.map((stage) => [
      stage.key,
      apps.filter((a) => a.status === stage.key).length,
    ])
  ) as Record<(typeof PIPELINE_STAGES)[number]["key"], number>;

  return (
    <div className="animate-fade-in space-y-6">
      <PageHeader
        title="Applications"
        description="Generate an AI draft (cover letter + tailored skills), review it, then Approve — nothing is marked applied without you."
      />

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
        >
          <Icon name="alert" size={15} className="mt-0.5 shrink-0" />
          {error}
        </div>
      )}

      {/* Pipeline overview */}
      {apps.length > 0 && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
          {PIPELINE_STAGES.map((stage, i) => (
            <div
              key={stage.key}
              className={clsx(
                "rounded-xl border bg-white p-3.5",
                stageCounts[stage.key] > 0 ? "border-ink-200 shadow-[0_1px_3px_rgba(16,24,40,0.05)]" : "border-ink-100 opacity-60"
              )}
            >
              <div className="flex items-center justify-between">
                <p className="tnum text-xl font-semibold text-ink-900">
                  {stageCounts[stage.key]}
                </p>
                <span
                  aria-hidden="true"
                  className={clsx(
                    "flex h-6 w-6 items-center justify-center rounded-full text-[10px] font-bold",
                    stageCounts[stage.key] > 0
                      ? "bg-brand-100 text-brand-700"
                      : "bg-ink-100 text-ink-400"
                  )}
                >
                  {i + 1}
                </span>
              </div>
              <p className="mt-0.5 text-[11px] font-medium uppercase tracking-wide text-ink-500">
                {stage.label}
              </p>
            </div>
          ))}
        </div>
      )}

      {apps.length === 0 ? (
        <Card>
          <EmptyState
            icon="briefcase"
            title="No applications yet"
            description="Match against jobs and apply to create your first draft."
            action={
              <Link
                href="/jobs"
                className="text-sm font-medium text-brand-600 hover:underline"
              >
                Browse jobs →
              </Link>
            }
          />
        </Card>
      ) : (
        <div className="space-y-4">
          {apps.map((a) => {
            const next = NEXT_STATUS[a.status];
            const expanded = expandedId === a.application_id;
            const draftSkills = Array.isArray(
              (a.draft_resume as { skills?: string[] } | null)?.skills
            )
              ? (a.draft_resume as { skills: string[] }).skills
              : [];
            return (
              <Card key={a.application_id} className="animate-fade-in">
                <div className="flex flex-col gap-3 px-5 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
                  <div className="flex min-w-0 items-start gap-3">
                    <span
                      aria-hidden="true"
                      className={clsx(
                        "mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg",
                        a.status === "applied" || a.status === "offer"
                          ? "bg-emerald-50 text-emerald-600"
                          : a.status === "rejected"
                            ? "bg-rose-50 text-rose-600"
                            : "bg-brand-50 text-brand-600"
                      )}
                    >
                      <Icon name="briefcase" size={15} />
                    </span>
                    <div className="min-w-0">
                      <Link
                        href={`/jobs/${a.job_id}`}
                        className="text-sm font-semibold text-ink-900 hover:text-brand-600"
                      >
                        {a.job_title}
                      </Link>
                      <p className="text-xs text-ink-500">{a.company}</p>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={statusTone(a.status)} dot>
                      {a.status}
                    </Badge>
                    {a.status === "drafted" && (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={draftingId === a.application_id}
                        onClick={() => generateDraft(a.application_id)}
                      >
                        <Icon name="sparkles" size={12} />
                        {a.draft_cover_letter ? "Regenerate draft" : "Generate draft"}
                      </Button>
                    )}
                    {a.draft_cover_letter && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() =>
                          setExpandedId(expanded ? null : a.application_id)
                        }
                        aria-expanded={expanded}
                        aria-controls={`draft-${a.application_id}`}
                      >
                        {expanded ? "Hide draft" : "View draft"}
                      </Button>
                    )}
                    {next && (
                      <Button
                        size="sm"
                        variant={next.variant}
                        onClick={() => setStatus(a.application_id, next.to)}
                      >
                        {next.label}
                      </Button>
                    )}
                    {a.status !== "withdrawn" && a.status !== "applied" && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setStatus(a.application_id, "withdrawn")}
                        className="hover:bg-rose-50 hover:text-rose-600"
                      >
                        Withdraw
                      </Button>
                    )}
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={() =>
                        setReviewId(reviewId === a.application_id ? null : a.application_id)
                      }
                      aria-expanded={reviewId === a.application_id}
                    >
                      {reviewId === a.application_id ? "Hide package" : "Review package"}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() =>
                        setStatusMenuId(
                          statusMenuId === a.application_id ? null : a.application_id
                        )
                      }
                      aria-expanded={statusMenuId === a.application_id}
                    >
                      Change status
                    </Button>
                  </div>
                </div>
                {statusMenuId === a.application_id && (
                  <div className="flex flex-wrap items-center gap-2 border-t border-ink-100 bg-ink-50/60 px-5 py-3 sm:px-6">
                    <label
                      htmlFor={`status-${a.application_id}`}
                      className="text-xs font-medium text-ink-600"
                    >
                      Move to status
                    </label>
                    <select
                      id={`status-${a.application_id}`}
                      defaultValue=""
                      onChange={(e) => {
                        if (e.target.value) {
                          void setStatus(a.application_id, e.target.value);
                          setStatusMenuId(null);
                        }
                      }}
                      className="rounded-lg border border-ink-300 bg-white px-3 py-1.5 text-sm focus:border-brand-500 focus:outline-none focus:ring-4 focus:ring-brand-500/10"
                    >
                      <option value="">Choose status…</option>
                      {(
                        a.allowed_next_statuses ??
                        EXTRA_TRANSITIONS[a.status] ?? []
                      ).map((status) => (
                        <option key={status} value={status}>
                          {status}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
                {reviewId === a.application_id && (
                  <ApplicationReviewPanel
                    applicationId={a.application_id}
                    onChanged={() => void load()}
                  />
                )}
                {expanded && a.draft_cover_letter && (
                  <div
                    id={`draft-${a.application_id}`}
                    className="space-y-4 border-t border-ink-100 bg-ink-50/60 px-5 py-4 sm:px-6"
                  >
                    <div>
                      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
                        Cover letter draft
                      </h3>
                      <pre className="whitespace-pre-wrap rounded-xl border border-ink-200 bg-white p-4 font-sans text-sm leading-relaxed text-ink-700">
                        {a.draft_cover_letter}
                      </pre>
                    </div>
                    {draftSkills.length > 0 && (
                      <div>
                        <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
                          Tailored skills order
                        </h3>
                        <div className="flex flex-wrap gap-1.5">
                          {draftSkills.map((s, i) => (
                            <Badge key={`${s}-${i}`} tone={i < 3 ? "brand" : "neutral"}>
                              {i < 3 ? `${i + 1}. ` : ""}
                              {s}
                            </Badge>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
