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
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { ApplicationReviewPanel } from "@/components/ApplicationReviewPanel";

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

function statusTone(
  status: string
): "warning" | "brand" | "success" | "neutral" | "danger" {
  switch (status) {
    case "approved":
    case "interview":
    case "assessment":
      return "brand";
    case "applied":
    case "offer":
      return "success";
    case "withdrawn":
    case "archived":
      return "neutral";
    case "rejected":
      return "danger";
    default:
      return "warning";
  }
}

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

  return (
    <div className="animate-fade-in space-y-8">
      <div>
        <h1 className="text-2xl font-bold">Applications</h1>
        <p className="mt-1 text-sm text-gray-500">
          Generate an AI draft (cover letter + tailored skills), review it, then
          Approve — nothing is marked applied without you.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          {error}
        </div>
      )}

      {apps.length === 0 ? (
        <Card>
          <EmptyState
            icon="🗂️"
            title="No applications yet"
            description="Match against jobs and apply to create your first draft."
            action={
              <Link
                href="/jobs"
                className="text-sm font-medium text-indigo-600 hover:underline"
              >
                Browse Jobs →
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
                  <div className="min-w-0">
                    <Link
                      href={`/jobs/${a.job_id}`}
                      className="text-sm font-medium hover:text-indigo-600"
                    >
                      {a.job_title}
                    </Link>
                    <p className="text-xs text-gray-500">{a.company}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={statusTone(a.status)}>{a.status}</Badge>
                    {a.status === "drafted" && (
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={draftingId === a.application_id}
                        onClick={() => generateDraft(a.application_id)}
                        className="border-indigo-200 text-indigo-700 hover:bg-indigo-50"
                      >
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
                  <div className="flex flex-wrap items-center gap-2 border-t bg-gray-50/50 px-5 py-3 sm:px-6">
                    <label
                      htmlFor={`status-${a.application_id}`}
                      className="text-xs font-medium text-gray-600"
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
                      className="rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-sm"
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
                    className="space-y-4 border-t bg-gray-50/50 px-5 py-4 sm:px-6"
                  >
                    <div>
                      <h3 className="mb-2 text-sm font-semibold">
                        Cover letter draft
                      </h3>
                      <pre className="whitespace-pre-wrap rounded-lg border bg-white p-4 font-sans text-sm text-gray-700">
                        {a.draft_cover_letter}
                      </pre>
                    </div>
                    {draftSkills.length > 0 && (
                      <div>
                        <h3 className="mb-2 text-sm font-semibold">
                          Tailored skills order
                        </h3>
                        <div className="flex flex-wrap gap-1.5">
                          {draftSkills.map((s, i) => (
                            <Badge key={`${s}-${i}`} tone={i < 3 ? "brand" : "neutral"}>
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
