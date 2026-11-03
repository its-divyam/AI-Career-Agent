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
import { Card, CardBody } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { ListSkeleton } from "@/components/ui/Skeleton";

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
          icon="📄"
          title="No resume selected"
          description="Upload a resume first, then run a skill-gap analysis from your dashboard."
          action={
            <Link
              href="/upload"
              className="text-sm font-medium text-indigo-600 hover:underline"
            >
              Upload Resume →
            </Link>
          }
        />
      </Card>
    );
  }

  return (
    <div className="mx-auto max-w-4xl animate-fade-in space-y-8">
      <div>
        <h1 className="text-2xl font-bold">Skill Gap Analysis</h1>
        <p className="mt-1 text-sm text-gray-500">
          Target role:{" "}
          <span className="font-medium text-gray-700">{role}</span>
        </p>
      </div>

      {loading && (
        <div role="status" aria-live="polite" className="space-y-4">
          <span className="sr-only">
            Analyzing your skills against {role} requirements…
          </span>
          <p className="text-sm text-gray-500">
            Analyzing your skills against {role} requirements…
          </p>
          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <div className="rounded-xl border bg-white p-6">
              <ListSkeleton rows={2} />
            </div>
            <div className="rounded-xl border bg-white p-6">
              <ListSkeleton rows={2} />
            </div>
          </div>
        </div>
      )}

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"
        >
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-8">
          <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
            <Card>
              <CardBody>
                <h2 className="mb-4 text-lg font-semibold text-emerald-700">
                  Skills You Have ({result.have.length})
                </h2>
                <div className="flex flex-wrap gap-2">
                  {result.have.length === 0 ? (
                    <p className="text-sm text-gray-500">
                      No matching skills found
                    </p>
                  ) : (
                    result.have.map((skill, i) => (
                      <Badge key={i} tone="success" className="text-sm">
                        {skill}
                      </Badge>
                    ))
                  )}
                </div>
              </CardBody>
            </Card>

            <Card>
              <CardBody>
                <h2 className="mb-4 text-lg font-semibold text-rose-700">
                  Skills Missing ({result.missing.length})
                </h2>
                <div className="flex flex-wrap gap-2">
                  {result.missing.length === 0 ? (
                    <p className="text-sm text-gray-500">
                      You have all required skills!
                    </p>
                  ) : (
                    result.missing.map((skill, i) => (
                      <Badge key={i} tone="danger" className="text-sm">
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
              <h2 className="mb-4 text-lg font-semibold">Recommendations</h2>
              <div className="space-y-4">
                {result.recommendations.map((rec, i) => (
                  <Card key={i}>
                    <CardBody>
                      <h3 className="mb-2 font-medium text-indigo-700">
                        {rec.skill}
                      </h3>
                      <p className="mb-2 text-sm text-gray-600">
                        {rec.project_idea}
                      </p>
                      <a
                        href={rec.resource}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-xs text-indigo-500 hover:underline"
                      >
                        Find resources →
                      </a>
                    </CardBody>
                  </Card>
                ))}
              </div>
            </div>
          )}

          <Card>
            <CardBody>
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-lg font-semibold">Interview Prep</h2>
                {skillGapId && (
                  <Button
                    size="sm"
                    onClick={generateQuestions}
                    loading={questionsLoading}
                  >
                    {questions
                      ? "Regenerate Questions"
                      : "Generate Interview Questions"}
                  </Button>
                )}
              </div>
              {questionsError && (
                <div
                  role="alert"
                  className="mb-3 rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700"
                >
                  {questionsError}
                </div>
              )}
              {questions && questions.length > 0 ? (
                <ol className="space-y-3">
                  {questions.map((q, i) => (
                    <li key={i} className="text-sm">
                      <span className="mr-2 font-medium text-indigo-700">
                        {i + 1}.
                      </span>
                      {q.skill && (
                        <Badge tone="brand" className="mr-2">
                          {q.skill}
                        </Badge>
                      )}
                      <span className="text-gray-700">{q.question}</span>
                    </li>
                  ))}
                </ol>
              ) : (
                !questionsLoading && (
                  <p className="text-sm text-gray-500">
                    Generate questions tailored to your skill gaps — recruiters
                    often probe exactly these areas.
                  </p>
                )
              )}
            </CardBody>
          </Card>

          <div className="flex flex-wrap gap-4">
            <Link
              href="/upload"
              className="inline-flex items-center rounded-lg border border-gray-300 bg-white px-4 py-2 text-sm text-gray-700 transition-colors hover:bg-gray-50"
            >
              ← Upload New Resume
            </Link>
            <Link
              href="/dashboard"
              className="inline-flex items-center rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-indigo-700"
            >
              Go to Dashboard →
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
