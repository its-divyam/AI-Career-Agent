"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { ApplicationReviewPackage } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { SelectField } from "@/components/ui/Field";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";

interface ResumeItem {
  resume_id: string;
  target_role: string;
  ats_score: number;
  version: number;
  created_at: string | null;
}

interface AppItem {
  application_id: string;
  job_id: string;
  job_title: string;
  company: string | null;
  status: string;
}

type ProfileData = Awaited<ReturnType<typeof api.profile.get>>;

function JsonPreview({ data }: { data: unknown }) {
  return (
    <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border bg-gray-50 p-4 text-xs text-gray-700">
      {JSON.stringify(data, null, 2)}
    </pre>
  );
}

export default function ResumeStudioPage() {
  const router = useRouter();
  const toast = useToast();
  const [resumes, setResumes] = useState<ResumeItem[]>([]);
  const [apps, setApps] = useState<AppItem[]>([]);
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [resumeId, setResumeId] = useState("");
  const [parsedResume, setParsedResume] = useState<Record<string, unknown> | null>(null);
  const [appId, setAppId] = useState("");
  const [review, setReview] = useState<ApplicationReviewPackage | null>(null);
  const [loading, setLoading] = useState(true);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState<string | null>(null);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    void (async () => {
      try {
        const [resumeData, appData, profileData] = await Promise.all([
          api.resume.list().catch(() => []),
          api.applications.list().catch(() => []),
          api.profile.get().catch(() => null),
        ]);
        setResumes(resumeData);
        setApps(appData);
        setProfile(profileData);
        if (resumeData.length > 0) setResumeId(resumeData[0].resume_id);
        if (appData.length > 0) setAppId(appData[0].application_id);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load resume studio");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!resumeId) return;
    let cancelled = false;
    void (async () => {
      try {
        const data = await api.resume.get(resumeId);
        if (!cancelled) setParsedResume(data.parsed);
      } catch {
        if (!cancelled) setParsedResume(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [resumeId]);

  async function loadReview(applicationId: string) {
    if (!applicationId) {
      setReview(null);
      return;
    }
    setReviewLoading(true);
    setError("");
    try {
      setReview(await api.applications.review(applicationId));
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to load application package";
      setError(msg);
      setReview(null);
      toast.error(msg);
    } finally {
      setReviewLoading(false);
    }
  }

  useEffect(() => {
    if (loading || !appId) return;
    let cancelled = false;
    void (async () => {
      try {
        const data = await api.applications.review(appId);
        if (!cancelled) setReview(data);
      } catch (err: unknown) {
        if (!cancelled) {
          const msg = err instanceof Error ? err.message : "Failed to load application package";
          setError(msg);
          setReview(null);
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [loading, appId]);

  async function download(
    key: string,
    action: () => Promise<unknown>,
    label: string
  ) {
    setDownloading(key);
    try {
      await action();
      toast.success(`${label} downloaded.`);
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Download failed");
    } finally {
      setDownloading(null);
    }
  }

  async function setVariantStatus(status: "draft" | "approved" | "rejected") {
    if (!appId || !review?.variant) return;
    try {
      const updated = await api.applications.updateVariant(
        appId,
        review.variant.variant_id,
        status
      );
      setReview({ ...review, variant: updated });
      toast.success(`Variant marked ${status}.`);
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Update failed");
    }
  }

  async function preparePackage() {
    if (!appId) return;
    setReviewLoading(true);
    try {
      await api.applications.prepare(appId);
      toast.success("Application package prepared.");
      await loadReview(appId);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Preparation failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setReviewLoading(false);
    }
  }

  if (loading) {
    return <PageSkeleton label="Loading resume studio…" />;
  }

  const selectedResume = resumes.find((r) => r.resume_id === resumeId) ?? null;

  return (
    <div className="animate-fade-in space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Resume Studio</h1>
          <p className="mt-1 text-sm text-gray-500">
            Preview your parsed profile, tailored resume variants, cover letters
            and generated documents. Your original resume is never modified.
          </p>
        </div>
        <Link href="/upload" className="text-sm font-medium text-indigo-600 hover:underline">
          + Upload Resume
        </Link>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          {error}
        </div>
      )}

      <Card>
        <CardHeader title="Candidate profile" />
        <CardBody>
          {!profile ? (
            <EmptyState
              icon="👤"
              title="No parsed profile yet"
              description="Upload a resume to extract your profile. Personal facts can be set in Job Preferences."
              action={
                <Link href="/preferences" className="text-sm font-medium text-indigo-600 hover:underline">
                  Open Job Preferences →
                </Link>
              }
            />
          ) : (
            <div className="space-y-3 text-sm">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <p className="text-xs uppercase tracking-wide text-gray-400">Name</p>
                  <p className="font-medium">{profile.name || "—"}</p>
                </div>
                <div>
                  <p className="text-xs uppercase tracking-wide text-gray-400">Location</p>
                  <p>{profile.location || "—"}</p>
                </div>
                <div>
                  <p className="text-xs uppercase tracking-wide text-gray-400">Experience</p>
                  <p>
                    {profile.years_experience != null
                      ? `${profile.years_experience} years`
                      : "Not detected"}
                  </p>
                </div>
                <div>
                  <p className="text-xs uppercase tracking-wide text-gray-400">Education</p>
                  <p>
                    {profile.degree || "—"}
                    {profile.degree_field ? ` · ${profile.degree_field}` : ""}
                    {profile.graduation_year ? ` (${profile.graduation_year})` : ""}
                  </p>
                </div>
              </div>
              {profile.skills.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {profile.skills.slice(0, 30).map((skill) => (
                    <Badge key={skill} tone="brand">
                      {skill}
                    </Badge>
                  ))}
                </div>
              )}
              {profile.missing_fields.length > 0 && (
                <p className="text-xs text-amber-700">
                  Missing profile fields: {profile.missing_fields.join(", ")}
                </p>
              )}
              {profile.edit_hint && (
                <p className="text-xs text-gray-500">{profile.edit_hint}</p>
              )}
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Parsed resume preview" />
        <CardBody className="space-y-4">
          {resumes.length === 0 ? (
            <EmptyState
              icon="📄"
              title="No resumes uploaded yet"
              description="Upload a PDF or DOCX resume to preview its parsed structure."
            />
          ) : (
            <>
              <div className="max-w-md">
                <SelectField
                  label="Resume"
                  value={resumeId}
                  onChange={(e) => {
                    setResumeId(e.target.value);
                    setParsedResume(null);
                  }}
                >
                  {resumes.map((r) => (
                    <option key={r.resume_id} value={r.resume_id}>
                      {r.target_role} (v{r.version}, ATS {r.ats_score})
                    </option>
                  ))}
                </SelectField>
              </div>
              {selectedResume && (
                <p className="text-xs text-gray-500">
                  ATS score: <span className="font-semibold">{selectedResume.ats_score}/100</span>
                </p>
              )}
              {resumeId && parsedResume ? (
                <JsonPreview data={parsedResume} />
              ) : (
                <p className="text-sm text-gray-500">Loading parsed resume…</p>
              )}
            </>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Application packages & document downloads" />
        <CardBody className="space-y-4">
          {apps.length === 0 ? (
            <EmptyState
              icon="🗂️"
              title="No application packages yet"
              description="Create an application from Recommended Jobs, then prepare it to generate tailored documents."
              action={
                <Link href="/jobs/recommended" className="text-sm font-medium text-indigo-600 hover:underline">
                  Browse Recommended Jobs →
                </Link>
              }
            />
          ) : (
            <>
              <div className="flex flex-wrap items-end gap-3">
                <div className="min-w-[260px] flex-1">
                  <SelectField
                    label="Application"
                    value={appId}
                    onChange={(e) => setAppId(e.target.value)}
                  >
                    {apps.map((a) => (
                      <option key={a.application_id} value={a.application_id}>
                        {a.job_title} — {a.company ?? "—"} ({a.status})
                      </option>
                    ))}
                  </SelectField>
                </div>
                <Button
                  variant="secondary"
                  onClick={preparePackage}
                  loading={reviewLoading}
                  disabled={!appId || reviewLoading}
                >
                  Prepare package
                </Button>
              </div>

              {reviewLoading && !review && (
                <p className="text-sm text-gray-500">Loading package…</p>
              )}

              {review && (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="neutral">{review.application.status}</Badge>
                    {review.variant && (
                      <Badge
                        tone={
                          review.variant.approval_status === "approved"
                            ? "success"
                            : review.variant.approval_status === "rejected"
                              ? "danger"
                              : "warning"
                        }
                      >
                        variant: {review.variant.approval_status}
                      </Badge>
                    )}
                    {review.warnings.length > 0 && (
                      <Badge tone="warning">
                        {review.warnings.length} verification warning
                        {review.warnings.length === 1 ? "" : "s"}
                      </Badge>
                    )}
                  </div>

                  {review.warnings.length > 0 && (
                    <ul className="list-inside list-disc space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                      {review.warnings.map((warning, i) => (
                        <li key={i}>{warning}</li>
                      ))}
                    </ul>
                  )}

                  <div className="grid gap-4 lg:grid-cols-2">
                    <div>
                      <h3 className="mb-2 text-sm font-semibold">Cover letter</h3>
                      {review.cover_letter ? (
                        <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg border bg-white p-4 font-sans text-sm text-gray-700">
                          {review.cover_letter}
                        </pre>
                      ) : (
                        <p className="text-sm text-gray-500">Not generated yet.</p>
                      )}
                    </div>
                    <div>
                      <h3 className="mb-2 text-sm font-semibold">Tailored resume</h3>
                      {review.tailored_resume ? (
                        <JsonPreview data={review.tailored_resume} />
                      ) : (
                        <p className="text-sm text-gray-500">Not generated yet.</p>
                      )}
                    </div>
                  </div>

                  {review.variant && (
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs text-gray-500">Variant approval:</span>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => void setVariantStatus("approved")}
                      >
                        Approve variant
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => void setVariantStatus("rejected")}
                      >
                        Reject variant
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => void setVariantStatus("draft")}
                      >
                        Reset to draft
                      </Button>
                    </div>
                  )}

                  <div>
                    <h3 className="mb-2 text-sm font-semibold">Generated documents</h3>
                    <div className="flex flex-wrap gap-2">
                      {(
                        [
                          ["resume", "Resume"],
                          ["cover_letter", "Cover letter"],
                          ["answers", "Application answers"],
                        ] as const
                      ).flatMap(([docType, label]) => {
                        const pdfKey = `${docType}-pdf`;
                        const docxKey = `${docType}-docx`;
                        return [
                          <Button
                            key={pdfKey}
                            size="sm"
                            variant="secondary"
                            loading={downloading === pdfKey}
                            onClick={() =>
                              void download(
                                pdfKey,
                                () => api.applications.downloadDocument(appId, docType, "pdf"),
                                `${label} PDF`
                              )
                            }
                          >
                            {label} PDF
                          </Button>,
                          <Button
                            key={docxKey}
                            size="sm"
                            variant="ghost"
                            loading={downloading === docxKey}
                            onClick={() =>
                              void download(
                                docxKey,
                                () => api.applications.downloadDocument(appId, docType, "docx"),
                                `${label} DOCX`
                              )
                            }
                          >
                            {label} DOCX
                          </Button>,
                        ];
                      })}
                    </div>
                  </div>

                  {review.answers.length > 0 && (
                    <div>
                      <h3 className="mb-2 text-sm font-semibold">
                        Application answers ({review.answers.length})
                      </h3>
                      <ul className="space-y-2">
                        {review.answers.map((answer) => (
                          <li key={answer.question_key} className="rounded-lg border p-3 text-sm">
                            <p className="font-medium">{answer.question}</p>
                            <p className="mt-1 whitespace-pre-wrap text-gray-700">
                              {answer.effective_answer || "(needs your input)"}
                            </p>
                            <Badge
                              tone={
                                answer.verification_status === "verified"
                                  ? "success"
                                  : answer.verification_status === "needs_info"
                                    ? "warning"
                                    : "neutral"
                              }
                              className="mt-2"
                            >
                              {answer.verification_status}
                            </Badge>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
