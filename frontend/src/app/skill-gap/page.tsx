"use client";

import { Suspense, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { useTaskPoll } from "@/lib/useTask";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { ListSkeleton } from "@/components/ui/Skeleton";
import clsx from "clsx";

interface Recommendation {
  skill: string;
  project_idea: string;
  resource: string;
}

interface InterviewQuestion {
  skill: string | null;
  question: string;
}

function SkillGapContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const resumeId = searchParams.get("resume_id");
  const role = searchParams.get("role");

  const { state: task, start } = useTaskPoll();
  const [questions, setQuestions] = useState<InterviewQuestion[] | null>(null);
  const [questionsLoading, setQuestionsLoading] = useState(false);
  const [questionsError, setQuestionsError] = useState("");

  const skillGapId =
    task.status === "success"
      ? (task.result.skill_gap_id as string | undefined)
      : undefined;

  async function generateQuestions() {
    if (!skillGapId) return;
    setQuestionsLoading(true);
    setQuestionsError("");
    try {
      const res = await api.skillGap.interviewQuestions(skillGapId);
      setQuestions(res.questions);
    } catch (err: unknown) {
      setQuestionsError(
        err instanceof Error ? err.message : "Failed to generate questions"
      );
    } finally {
      setQuestionsLoading(false);
    }
  }

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    if (resumeId && role) {
      start(() => api.tasks.skillGap(resumeId, role));
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resumeId, role]);

  const result =
    task.status === "success"
      ? {
          have: (task.result.have ?? []) as string[],
          missing: (task.result.missing ?? []) as string[],
          recommendations: (task.result.recommendations ??
            []) as Recommendation[],
        }
      : null;
  const error = task.status === "error" ? task.error : "";
  const loading = task.status === "pending" || task.status === "idle";

  if (!resumeId || !role) {
    return (
      <Card className="mx-auto mt-16 max-w-2xl">
        <EmptyState
          icon="fileText"
          title="No resume selected"
          description="Upload a resume first, then run a skill-gap analysis from your dashboard."
          action={
            <Link
              href="/upload"
              className="text-sm font-medium text-brand-600 hover:underline"
            >
              Upload resume →
            </Link>
          }
        />
      </Card>
    );
  }

  const totalSkills = result ? result.have.length + result.missing.length : 0;
  const coverage = totalSkills > 0 ? Math.round((result!.have.length / totalSkills) * 100) : 0;

  return (
    <div className="mx-auto max-w-4xl animate-fade-in space-y-7">
      <PageHeader
        title="Skill gap analysis"
        description={
          <>
            Target role:{" "}
            <span className="font-semibold text-ink-800">{role}</span>
          </>
        }
      />

      {loading && (
        <div role="status" aria-live="polite" className="space-y-4">
          <span className="sr-only">
            Analyzing your skills against {role} requirements…
          </span>
          <p className="flex items-center gap-2 text-sm text-ink-500">
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
            Analyzing your skills against {role} requirements…
          </p>
          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <div className="rounded-2xl border border-ink-200 bg-white p-6">
              <ListSkeleton rows={2} />
            </div>
            <div className="rounded-2xl border border-ink-200 bg-white p-6">
              <ListSkeleton rows={2} />
            </div>
          </div>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
        >
          <Icon name="alert" size={15} className="mt-0.5 shrink-0" />
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-7">
          {/* Coverage summary */}
          <Card>
            <CardBody className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-ink-900">Role readiness</p>
                  <p className="text-xs text-ink-500">
                    {result.have.length} of {totalSkills} required skills present
                  </p>
                </div>
                <span
                  className={clsx(
                    "tnum text-2xl font-semibold",
                    coverage >= 70 ? "text-emerald-600" : coverage >= 45 ? "text-amber-600" : "text-rose-600"
                  )}
                >
                  {coverage}%
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-ink-100">
                <div
                  className={clsx(
                    "h-full rounded-full transition-all",
                    coverage >= 70 ? "bg-emerald-500" : coverage >= 45 ? "bg-amber-500" : "bg-rose-500"
                  )}
                  style={{ width: `${coverage}%` }}
                />
              </div>
            </CardBody>
          </Card>

          <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
            <Card>
              <CardHeader
                title={
                  <span className="flex items-center gap-2">
                    <Icon name="checkCircle" size={16} className="text-emerald-500" />
                    Skills you have ({result.have.length})
                  </span>
                }
              />
              <CardBody>
                <div className="flex flex-wrap gap-2">
                  {result.have.length === 0 ? (
                    <p className="text-sm text-ink-500">No matching skills found</p>
                  ) : (
                    result.have.map((skill, i) => (
                      <Badge key={i} tone="success" className="!text-[13px] !px-2.5 !py-1">
                        {skill}
                      </Badge>
                    ))
                  )}
                </div>
              </CardBody>
            </Card>

            <Card>
              <CardHeader
                title={
                  <span className="flex items-center gap-2">
                    <Icon name="crosshair" size={16} className="text-rose-500" />
                    Skills missing ({result.missing.length})
                  </span>
                }
              />
              <CardBody>
                <div className="flex flex-wrap gap-2">
                  {result.missing.length === 0 ? (
                    <p className="text-sm text-ink-500">
                      You have all required skills!
                    </p>
                  ) : (
                    result.missing.map((skill, i) => (
                      <Badge key={i} tone="danger" className="!text-[13px] !px-2.5 !py-1">
                        {skill}
                      </Badge>
                    ))
                  )}
                </div>
              </CardBody>
            </Card>
          </div>

          {result.recommendations.length > 0 && (
            <div>
              <h2 className="mb-4 flex items-center gap-2 text-base font-semibold text-ink-900">
                <Icon name="zap" size={16} className="text-brand-500" />
                Recommendations
              </h2>
              <div className="grid gap-4 md:grid-cols-2">
                {result.recommendations.map((rec, i) => (
                  <Card key={i}>
                    <CardBody className="space-y-2.5">
                      <h3 className="flex items-center gap-2 text-sm font-semibold text-brand-700">
                        <span className="flex h-6 w-6 items-center justify-center rounded-md bg-brand-100 text-[11px] font-bold text-brand-700">
                          {i + 1}
                        </span>
                        {rec.skill}
                      </h3>
                      <p className="text-sm leading-relaxed text-ink-600">
                        {rec.project_idea}
                      </p>
                      <a
                        href={rec.resource}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline"
                      >
                        Find resources
                        <Icon name="external" size={11} />
                      </a>
                    </CardBody>
                  </Card>
                ))}
              </div>
            </div>
          )}

          <Card>
            <CardHeader
              title="Interview prep"
              description="Generate questions tailored to your skill gaps — recruiters often probe exactly these areas."
              action={
                skillGapId && (
                  <Button
                    size="sm"
                    onClick={generateQuestions}
                    loading={questionsLoading}
                  >
                    {questions ? "Regenerate questions" : "Generate interview questions"}
                  </Button>
                )
              }
            />
            <CardBody>
              {questionsError && (
                <div
                  role="alert"
                  className="mb-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700"
                >
                  {questionsError}
                </div>
              )}
              {questions && questions.length > 0 ? (
                <ol className="space-y-3.5">
                  {questions.map((q, i) => (
                    <li key={i} className="flex items-start gap-3 text-sm">
                      <span className="tnum mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ink-100 text-[11px] font-semibold text-ink-600">
                        {i + 1}
                      </span>
                      <div>
                        {q.skill && (
                          <Badge tone="brand" className="mb-1 mr-2">
                            {q.skill}
                          </Badge>
                        )}
                        <span className="leading-relaxed text-ink-700">{q.question}</span>
                      </div>
                    </li>
                  ))}
                </ol>
              ) : (
                !questionsLoading && (
                  <p className="text-sm text-ink-500">
                    No questions generated yet.
                  </p>
                )
              )}
            </CardBody>
          </Card>

          <div className="flex flex-wrap gap-3">
            <Link
              href="/upload"
              className="inline-flex items-center gap-1.5 rounded-lg border border-ink-300 bg-white px-4 py-2 text-sm font-medium text-ink-700 shadow-sm transition-colors hover:bg-ink-50"
            >
              <Icon name="arrowLeft" size={14} />
              Upload new resume
            </Link>
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-brand-700"
            >
              Go to dashboard
              <Icon name="arrowRight" size={14} />
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}

export default function SkillGapPage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto max-w-4xl py-16">
          <ListSkeleton rows={4} />
        </div>
      }
    >
      <SkillGapContent />
    </Suspense>
  );
}
