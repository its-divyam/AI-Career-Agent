"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { ApplicationReviewPackage } from "@/lib/api";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { TextField } from "@/components/ui/Field";
import { useToast } from "@/components/ui/Toast";
import { formatDate } from "@/lib/format";

function asString(value: unknown): string {
  return typeof value === "string" ? value : value == null ? "" : String(value);
}

function toDatetimeLocal(value: unknown): string {
  const text = asString(value);
  if (!text) return "";
  const date = new Date(text);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`;
}

function toIsoOrNull(value: string): string | null {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return date.toISOString();
}

interface TrackingForm {
  job_url: string;
  notes: string;
  recruiter_name: string;
  recruiter_email: string;
  recruiter_phone: string;
  interview_at: string;
  follow_up_at: string;
  rejection_reason: string;
}

function trackingFrom(review: ApplicationReviewPackage): TrackingForm {
  const app = review.application;
  return {
    job_url: asString(app.job_url) || review.external_application_url || "",
    notes: asString(app.notes),
    recruiter_name: asString(app.recruiter_name),
    recruiter_email: asString(app.recruiter_email),
    recruiter_phone: asString(app.recruiter_phone),
    interview_at: toDatetimeLocal(app.interview_at),
    follow_up_at: toDatetimeLocal(app.follow_up_at),
    rejection_reason: asString(app.rejection_reason),
  };
}

export function ApplicationReviewPanel({
  applicationId,
  onChanged,
}: {
  applicationId: string;
  onChanged?: () => void;
}) {
  const toast = useToast();
  const [review, setReview] = useState<ApplicationReviewPackage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [coverLetter, setCoverLetter] = useState("");
  const [resumeJson, setResumeJson] = useState("");
  const [answerDrafts, setAnswerDrafts] = useState<Record<string, string>>({});
  const [tracking, setTracking] = useState<TrackingForm | null>(null);

  const applyReview = useCallback((data: ApplicationReviewPackage) => {
    setReview(data);
    setCoverLetter(data.cover_letter ?? data.application.draft_cover_letter ?? "");
    setResumeJson(
      JSON.stringify(data.tailored_resume ?? data.application.draft_resume ?? {}, null, 2)
    );
    const drafts: Record<string, string> = {};
    for (const answer of data.answers) {
      drafts[answer.question_key] = answer.effective_answer ?? "";
    }
    setAnswerDrafts(drafts);
    setTracking(trackingFrom(data));
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.applications.review(applicationId);
      applyReview(data);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load review package");
    } finally {
      setLoading(false);
    }
  }, [applicationId, applyReview]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const data = await api.applications.review(applicationId);
        if (!cancelled) applyReview(data);
      } catch (err: unknown) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Failed to load review package");
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [applicationId, applyReview]);

  async function run(key: string, action: () => Promise<unknown>, message: string) {
    setBusy(key);
    setError("");
    try {
      await action();
      toast.success(message);
      await load();
      onChanged?.();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Action failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setBusy(null);
    }
  }

  async function saveCoverLetter() {
    await run(
      "cover",
      () => api.applications.update(applicationId, { draft_cover_letter: coverLetter }),
      "Cover letter saved."
    );
  }

  async function saveResume() {
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(resumeJson) as Record<string, unknown>;
    } catch {
      setError("Tailored resume must be valid JSON.");
      return;
    }
    await run(
      "resume",
      () => api.applications.update(applicationId, { draft_resume: parsed }),
      "Tailored resume saved."
    );
  }

  async function saveTracking() {
    if (!tracking) return;
    await run(
      "tracking",
      () =>
        api.applications.update(applicationId, {
          job_url: tracking.job_url.trim() || null,
          notes: tracking.notes.trim() || null,
          recruiter_name: tracking.recruiter_name.trim() || null,
          recruiter_email: tracking.recruiter_email.trim() || null,
          recruiter_phone: tracking.recruiter_phone.trim() || null,
          interview_at: toIsoOrNull(tracking.interview_at),
          follow_up_at: toIsoOrNull(tracking.follow_up_at),
          rejection_reason: tracking.rejection_reason.trim() || null,
        }),
      "Tracking details saved."
    );
  }

  async function saveAnswer(questionKey: string) {
    const value = answerDrafts[questionKey] ?? "";
    await run(
      `answer-${questionKey}`,
      () => api.applications.updateAnswer(applicationId, questionKey, value),
      "Answer saved."
    );
  }

  async function download(
    key: string,
    action: () => Promise<unknown>,
    label: string
  ) {
    setBusy(key);
    try {
      await action();
      toast.success(`${label} downloaded.`);
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Download failed");
    } finally {
      setBusy(null);
    }
  }

  if (loading && !review) {
    return (
      <div className="border-t bg-gray-50/50 px-5 py-4 text-sm text-gray-500 sm:px-6">
        Loading review package…
      </div>
    );
  }

  if (!review) {
    return (
      <div className="border-t bg-gray-50/50 px-5 py-4 sm:px-6">
        {error && (
          <p role="alert" className="text-sm text-rose-700">
            {error}
          </p>
        )}
        <Button size="sm" variant="secondary" onClick={() => void load()}>
          Retry
        </Button>
      </div>
    );
  }

  const job = review.job ?? {};
  const match = review.match;
  const eligibility = review.eligibility;
  const variant = review.variant;

  return (
    <div className="space-y-6 border-t bg-gray-50/50 px-5 py-5 sm:px-6">
      {error && (
        <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">
          {error}
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">Application package review</h3>
          <p className="text-xs text-gray-500">
            {asString(job.title)} · {asString(job.company) || "—"}
            {review.external_application_url ? " · external application available" : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge tone="neutral">{review.application.status}</Badge>
          {match && match.classification != null && (
            <Badge tone="brand">{asString(match.classification)}</Badge>
          )}
          {eligibility && eligibility.status != null && (
            <Badge tone="neutral">eligibility: {asString(eligibility.status)}</Badge>
          )}
          {variant && (
            <Badge
              tone={
                variant.approval_status === "approved"
                  ? "success"
                  : variant.approval_status === "rejected"
                    ? "danger"
                    : "warning"
              }
            >
              variant: {variant.approval_status}
            </Badge>
          )}
        </div>
      </div>

      {review.external_application_url && (
        <div className="rounded-lg border border-indigo-100 bg-indigo-50/60 p-3 text-sm">
          <p className="text-xs text-indigo-800">
            This platform never auto-submits applications. Complete the
            application on the official site, then mark the status as applied.
          </p>
          <a
            href={review.external_application_url}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-1 inline-block text-xs font-medium text-indigo-700 hover:underline"
          >
            Open official application page ↗
          </a>
        </div>
      )}

      {review.warnings.length > 0 && (
        <ul className="list-inside list-disc space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
          {review.warnings.map((warning, i) => (
            <li key={i}>{warning}</li>
          ))}
        </ul>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor={`cover-${applicationId}`} className="text-sm font-semibold">
              Cover letter
            </label>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="secondary"
                loading={busy === "cover"}
                onClick={() => void saveCoverLetter()}
              >
                Save cover letter
              </Button>
            </div>
          </div>
          <textarea
            id={`cover-${applicationId}`}
            value={coverLetter}
            onChange={(e) => setCoverLetter(e.target.value)}
            rows={10}
            className="w-full rounded-lg border border-gray-300 bg-white px-3 py-2 font-sans text-sm text-gray-800 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
            placeholder="No cover letter generated yet."
          />
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <label htmlFor={`resume-${applicationId}`} className="text-sm font-semibold">
              Tailored resume (JSON)
            </label>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="secondary"
                loading={busy === "resume"}
                onClick={() => void saveResume()}
              >
                Save resume
              </Button>
              <Button
                size="sm"
                variant="ghost"
                loading={busy === "prepare"}
                onClick={() =>
                  void run(
                    "prepare",
                    () => api.applications.prepare(applicationId),
                    "Application package prepared."
                  )
                }
              >
                Prepare package
              </Button>
            </div>
          </div>
          <textarea
            id={`resume-${applicationId}`}
            value={resumeJson}
            onChange={(e) => setResumeJson(e.target.value)}
            rows={10}
            spellCheck={false}
            className="w-full rounded-lg border border-gray-300 bg-white px-3 py-2 font-mono text-xs text-gray-800 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
          />
        </div>
      </div>

      {review.answers.length > 0 && (
        <div className="space-y-3">
          <h4 className="text-sm font-semibold">Application answers</h4>
          {review.answers.map((answer) => (
            <div key={answer.question_key} className="rounded-lg border bg-white p-3">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <p className="text-sm font-medium">{answer.question}</p>
                <div className="flex items-center gap-2">
                  <Badge
                    tone={
                      answer.verification_status === "verified"
                        ? "success"
                        : answer.verification_status === "needs_info"
                          ? "warning"
                          : "neutral"
                    }
                  >
                    {answer.verification_status}
                  </Badge>
                  <Button
                    size="sm"
                    variant="secondary"
                    loading={busy === `answer-${answer.question_key}`}
                    onClick={() => void saveAnswer(answer.question_key)}
                  >
                    Save answer
                  </Button>
                </div>
              </div>
              <textarea
                aria-label={`Answer for ${answer.question}`}
                value={answerDrafts[answer.question_key] ?? ""}
                onChange={(e) =>
                  setAnswerDrafts({
                    ...answerDrafts,
                    [answer.question_key]: e.target.value,
                  })
                }
                rows={3}
                className="w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-800 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
                placeholder="Needs your input"
              />
              {answer.verification_notes.length > 0 && (
                <ul className="mt-1 list-inside list-disc text-xs text-amber-700">
                  {answer.verification_notes.map((note, i) => (
                    <li key={i}>{note}</li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
      )}

      <div className="space-y-2">
        <h4 className="text-sm font-semibold">Documents</h4>
        <div className="flex flex-wrap gap-2">
          {(
            [
              ["resume", "Resume"],
              ["cover_letter", "Cover letter"],
              ["answers", "Answers"],
            ] as const
          ).flatMap(([docType, label]) => [
            <Button
              key={`${docType}-pdf`}
              size="sm"
              variant="secondary"
              loading={busy === `${docType}-pdf`}
              onClick={() =>
                void download(
                  `${docType}-pdf`,
                  () => api.applications.downloadDocument(applicationId, docType, "pdf"),
                  `${label} PDF`
                )
              }
            >
              {label} PDF
            </Button>,
            <Button
              key={`${docType}-docx`}
              size="sm"
              variant="ghost"
              loading={busy === `${docType}-docx`}
              onClick={() =>
                void download(
                  `${docType}-docx`,
                  () => api.applications.downloadDocument(applicationId, docType, "docx"),
                  `${label} DOCX`
                )
              }
            >
              {label} DOCX
            </Button>,
          ])}
          {variant && (
            <>
              <Button
                size="sm"
                variant="secondary"
                loading={busy === "variant-pdf"}
                onClick={() =>
                  void download(
                    "variant-pdf",
                    () =>
                      api.applications.downloadVariant(
                        applicationId,
                        variant.variant_id,
                        "pdf"
                      ),
                    "Variant PDF"
                  )
                }
              >
                Variant PDF
              </Button>
              <Button
                size="sm"
                variant="ghost"
                loading={busy === "variant-docx"}
                onClick={() =>
                  void download(
                    "variant-docx",
                    () =>
                      api.applications.downloadVariant(
                        applicationId,
                        variant.variant_id,
                        "docx"
                      ),
                    "Variant DOCX"
                  )
                }
              >
                Variant DOCX
              </Button>
            </>
          )}
        </div>
        {variant && (
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <span className="text-xs text-gray-500">Resume variant:</span>
            {(["approved", "rejected", "draft"] as const).map((status) => (
              <Button
                key={status}
                size="sm"
                variant="ghost"
                loading={busy === `variant-${status}`}
                onClick={() =>
                  void run(
                    `variant-${status}`,
                    () =>
                      api.applications.updateVariant(
                        applicationId,
                        variant.variant_id,
                        status
                      ),
                    `Variant marked ${status}.`
                  )
                }
              >
                {status === "approved"
                  ? "Approve variant"
                  : status === "rejected"
                    ? "Reject variant"
                    : "Reset variant to draft"}
              </Button>
            ))}
          </div>
        )}
      </div>

      {tracking && (
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h4 className="text-sm font-semibold">Tracking details</h4>
            <Button
              size="sm"
              variant="secondary"
              loading={busy === "tracking"}
              onClick={() => void saveTracking()}
            >
              Save tracking
            </Button>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <TextField
              label="Job URL"
              value={tracking.job_url}
              onChange={(e) => setTracking({ ...tracking, job_url: e.target.value })}
            />
            <TextField
              label="Recruiter name"
              value={tracking.recruiter_name}
              onChange={(e) =>
                setTracking({ ...tracking, recruiter_name: e.target.value })
              }
            />
            <TextField
              label="Recruiter email"
              type="email"
              value={tracking.recruiter_email}
              onChange={(e) =>
                setTracking({ ...tracking, recruiter_email: e.target.value })
              }
            />
            <TextField
              label="Recruiter phone"
              value={tracking.recruiter_phone}
              onChange={(e) =>
                setTracking({ ...tracking, recruiter_phone: e.target.value })
              }
            />
            <TextField
              label="Interview at"
              type="datetime-local"
              value={tracking.interview_at}
              onChange={(e) =>
                setTracking({ ...tracking, interview_at: e.target.value })
              }
            />
            <TextField
              label="Follow up at"
              type="datetime-local"
              value={tracking.follow_up_at}
              onChange={(e) =>
                setTracking({ ...tracking, follow_up_at: e.target.value })
              }
            />
            <TextField
              label="Rejection reason"
              value={tracking.rejection_reason}
              onChange={(e) =>
                setTracking({ ...tracking, rejection_reason: e.target.value })
              }
            />
          </div>
          <div className="space-y-1">
            <label
              htmlFor={`notes-${applicationId}`}
              className="block text-sm font-medium text-gray-700"
            >
              Notes
            </label>
            <textarea
              id={`notes-${applicationId}`}
              value={tracking.notes}
              onChange={(e) => setTracking({ ...tracking, notes: e.target.value })}
              rows={3}
              className="w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm text-gray-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
            />
          </div>
        </div>
      )}

      {review.events.length > 0 && (
        <div>
          <h4 className="mb-2 text-sm font-semibold">Status history</h4>
          <ol className="space-y-1.5 text-xs text-gray-600">
            {review.events.map((event) => (
              <li key={event.event_id}>
                <span className="font-medium">
                  {event.from_status ?? "created"} → {event.to_status}
                </span>{" "}
                <span className="text-gray-400">
                  by {event.actor} · {formatDate(event.created_at)}
                </span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}
