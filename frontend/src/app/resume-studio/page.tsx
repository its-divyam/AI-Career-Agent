"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { ApplicationReviewPackage, RecommendationItem } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { SelectField } from "@/components/ui/Field";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { useTaskPoll } from "@/lib/useTask";
import QualityPanel, { type QualityData } from "@/components/resume/QualityPanel";
import AtsPanel, { type AtsData, type JobOption } from "@/components/resume/AtsPanel";
import RecommendationsPanel from "@/components/resume/RecommendationsPanel";
import ExtractionPanel, { type ExtractionData } from "@/components/resume/ExtractionPanel";
import ResumeEditor, { type EditableResume, type ExtractionPatchBody } from "@/components/resume/ResumeEditor";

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
    <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-xl border border-ink-200 bg-ink-950 p-4 font-mono text-xs leading-relaxed text-ink-100 scrollbar-slim">
      {JSON.stringify(data, null, 2)}
    </pre>
  );
}

export default function ResumeStudioPage() {
  const router = useRouter();
  const toast = useToast();
  const task = useTaskPoll();
  const [resumes, setResumes] = useState<ResumeItem[]>([]);
  const [apps, setApps] = useState<AppItem[]>([]);
  const [jobs, setJobs] = useState<JobOption[]>([]);
  const [profile, setProfile] = useState<ProfileData | null>(null);
  const [resumeId, setResumeId] = useState("");
  const [parsedResume, setParsedResume] = useState<EditableResume | null>(null);
  const [appId, setAppId] = useState("");
  const [review, setReview] = useState<ApplicationReviewPackage | null>(null);
  const [loading, setLoading] = useState(true);
  const [reviewLoading, setReviewLoading] = useState(false);
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState<string | null>(null);

  // Resume intelligence state
  const [extraction, setExtraction] = useState<ExtractionData | null>(null);
  const [quality, setQuality] = useState<QualityData | null>(null);
  const [qualityLoading, setQualityLoading] = useState(false);
  const [qualityRunning, setQualityRunning] = useState(false);
  const [ats, setAts] = useState<AtsData | null>(null);
  const [atsLoading, setAtsLoading] = useState(false);
  const [atsRunning, setAtsRunning] = useState(false);
  const [selectedJobId, setSelectedJobId] = useState("");
  const [recommendations, setRecommendations] = useState<RecommendationItem[]>([]);
  const [recsLoading, setRecsLoading] = useState(false);
  const [savingPatch, setSavingPatch] = useState(false);
  const [reparsing, setReparsing] = useState(false);
  const [fieldConfidence, setFieldConfidence] = useState<Record<string, number>>({});

  const notifyError = useCallback(
    (message: string) => {
      toast.error(message);
    },
    [toast]
  );

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    void (async () => {
      try {
        const [resumeData, appData, profileData, jobData] = await Promise.all([
          api.resume.list().catch(() => []),
          api.applications.list().catch(() => []),
          api.profile.get().catch(() => null),
          api.jobs.list().catch(() => []),
        ]);
        setResumes(resumeData);
        setApps(appData);
        setProfile(profileData);
        setJobs(
          jobData.map((j) => ({ job_id: j.job_id, title: j.title, company: j.company }))
        );        if (resumeData.length > 0) setResumeId(resumeData[0].resume_id);
        if (appData.length > 0) setAppId(appData[0].application_id);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load resume studio");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadIntelligence = useCallback(
    async (id: string) => {
      if (!id) return;
      setQualityLoading(true);
      setAtsLoading(true);
      setRecsLoading(true);
      // The intelligence API ships with this build; if the module graph is
      // somehow stale (hot-reload desync), degrade instead of crashing.
      if (!api.resumeIntel) {
        setExtraction(null);
        setQuality(null);
        setAts(null);
        setRecommendations([]);
        setQualityLoading(false);
        setAtsLoading(false);
        setRecsLoading(false);
        return;
      }
      try {
        const extractionData = await api.resumeIntel
          .extraction(id)
          .catch(() => null);
        setExtraction(extractionData);
      } finally {
        setQualityLoading(false);
      }
      try {
        setQuality(await api.resumeIntel.getQuality(id));
      } catch {
        setQuality(null);
      } finally {
        setQualityLoading(false);
      }
      try {
        const history = await api.resumeIntel.atsHistory(id);
        if (history.length > 0) {
          setAts(await api.resumeIntel.getAts(id, history[0].analysis_id));
        } else {
          setAts(null);
        }
      } catch {
        setAts(null);
      } finally {
        setAtsLoading(false);
      }
      try {
        const recs = await api.resumeIntel.recommendations(id);
        setRecommendations(recs.recommendations);
      } catch {
        setRecommendations([]);
      } finally {
        setRecsLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    if (!resumeId) return;
    let cancelled = false;
    void (async () => {
      try {
        const data = await api.resume.get(resumeId);
        if (!cancelled) {
          setParsedResume(data.parsed as unknown as EditableResume);
          const meta = (data.parsed as { parsing_meta?: { field_confidence?: Record<string, number> } })
            ?.parsing_meta?.field_confidence;
          setFieldConfidence(meta ?? {});
        }
      } catch {
        if (!cancelled) setParsedResume(null);
      }
      if (!cancelled) void loadIntelligence(resumeId);
    })();
    return () => {
      cancelled = true;
    };
  }, [resumeId, loadIntelligence]);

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

  async function runQuality() {
    if (!resumeId) return;
    if (!api.resumeIntel) {
      notifyError("Resume intelligence is unavailable in this build — refresh the page.");
      return;
    }
    setQualityRunning(true);
    try {
      await task.start(() => api.resumeIntel.runQuality(resumeId));
    } catch (err: unknown) {
      notifyError(err instanceof Error ? err.message : "Quality analysis failed");
    } finally {
      setQualityRunning(false);
    }
  }

  async function runAts(jobId: string, title?: string, description?: string) {
    if (!resumeId) return;
    if (!api.resumeIntel) {
      notifyError("Resume intelligence is unavailable in this build — refresh the page.");
      return;
    }
    setAtsRunning(true);
    try {
      await task.start(() =>
        api.resumeIntel.runAts(resumeId, {
          job_id: jobId && jobId !== "adhoc" ? jobId : undefined,
          job_title: title,
          job_description: description,
        })
      );
    } catch (err: unknown) {
      notifyError(err instanceof Error ? err.message : "ATS analysis failed");
    } finally {
      setAtsRunning(false);
    }
  }

  // Refresh analyses when a background task finishes.
  useEffect(() => {
    if (task.state.status === "success") {
      if (resumeId) void loadIntelligence(resumeId);
      void (async () => {
        try {
          const data = await api.resume.get(resumeId);
          setParsedResume(data.parsed as unknown as EditableResume);
          const meta = (data.parsed as { parsing_meta?: { field_confidence?: Record<string, number> } })
            ?.parsing_meta?.field_confidence;
          setFieldConfidence(meta ?? {});
          setResumes((prev) =>
            prev.map((r) =>
              r.resume_id === resumeId
                ? { ...r, ats_score: Number(data.ats_score ?? r.ats_score), version: data.version }
                : r
            )
          );
        } catch {
          /* keep previous */
        }
      })();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [task.state.status]);

  async function savePatch(patch: ExtractionPatchBody) {
    if (!resumeId) return;
    if (!api.resumeIntel) {
      notifyError("Resume intelligence is unavailable in this build — refresh the page.");
      return;
    }
    setSavingPatch(true);
    try {
      const result = await api.resumeIntel.patchExtraction(resumeId, patch);
      if (result.updated) {
        toast.success("Corrections saved. Reanalyze to refresh scores.");
        const data = await api.resume.get(resumeId);
        setParsedResume(data.parsed as unknown as EditableResume);
      } else {
        toast.success("Nothing to change — fields already match.");
      }
    } catch (err: unknown) {
      notifyError(err instanceof Error ? err.message : "Failed to save corrections");
    } finally {
      setSavingPatch(false);
    }
  }

  async function revalidate() {
    if (!resumeId) return;
    setSavingPatch(true);
    try {
      const data = await api.resume.get(resumeId);
      const meta = (data.parsed as { parsing_meta?: { field_confidence?: Record<string, number> } })
        ?.parsing_meta?.field_confidence;
      setFieldConfidence(meta ?? {});
      toast.success("Fields revalidated against the current analysis.");
    } catch (err: unknown) {
      notifyError(err instanceof Error ? err.message : "Revalidation failed");
    } finally {
      setSavingPatch(false);
    }
  }

  async function reparse() {
    if (!resumeId) return;
    if (!api.resumeIntel) {
      notifyError("Resume intelligence is unavailable in this build — refresh the page.");
      return;
    }
    setReparsing(true);
    try {
      await task.start(() => api.resumeIntel.reparse(resumeId, false));
      toast.success("Reparse finished.");
    } catch (err: unknown) {
      notifyError(err instanceof Error ? err.message : "Reparse failed");
    } finally {
      setReparsing(false);
    }
  }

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
      <PageHeader
        title="Resume Studio"
        description="Quality and job-specific ATS scores with full evidence, extracted-field corrections and tailored documents. Your original resume is never modified."
        actions={
          <Link
            href="/upload"
            className="inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-brand-700"
          >
            <Icon name="plus" size={14} />
            Upload resume
          </Link>
        }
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

      {resumes.length === 0 ? (
        <Card>
          <CardBody>
            <EmptyState
              icon="fileText"
              title="No resumes uploaded yet"
              description="Upload a PDF, DOCX or TXT resume to see quality and ATS analysis here."
              action={
                <Link
                  href="/upload"
                  className="text-sm font-medium text-brand-600 hover:underline"
                >
                  Upload your first resume →
                </Link>
              }
            />
          </CardBody>
        </Card>
      ) : (
        <>
          {/* Score overview */}
          <Card>
            <CardHeader
              title="Scores overview"
              description="Two different measures — quality is job-independent, ATS is per job description"
            />
            <CardBody>
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="rounded-xl bg-ink-50/70 p-4 ring-1 ring-inset ring-ink-100">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-400">
                    Resume quality score
                  </p>
                  <p className="tnum mt-1 text-2xl font-semibold text-ink-900">
                    {quality ? quality.total.toFixed(1) : selectedResume?.ats_score ?? "—"}
                    <span className="text-sm font-normal text-ink-400"> / 100</span>
                  </p>
                  <p className="mt-1 text-xs text-ink-500">Job-independent evaluation</p>
                </div>
                <div className="rounded-xl bg-ink-50/70 p-4 ring-1 ring-inset ring-ink-100">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-400">
                    Job ATS score
                  </p>
                  <p className="tnum mt-1 text-2xl font-semibold text-ink-900">
                    {ats ? ats.total.toFixed(1) : "—"}
                    <span className="text-sm font-normal text-ink-400"> / 100</span>
                  </p>
                  <p className="mt-1 text-xs text-ink-500">
                    {ats?.job_title ? `vs ${ats.job_title}` : "select a job below"}
                  </p>
                </div>
                <div className="rounded-xl bg-ink-50/70 p-4 ring-1 ring-inset ring-ink-100">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-400">
                    Parsing
                  </p>
                  <p className="mt-1 flex flex-wrap items-center gap-1.5">
                    <Badge tone={extraction?.status === "completed" ? "success" : "neutral"}>
                      {extraction?.status ?? "unknown"}
                    </Badge>
                    <Badge tone="neutral">v{selectedResume?.version ?? "?"}</Badge>
                    {extraction && extraction.warnings.length > 0 && (
                      <Badge tone="warning" dot>
                        {extraction.warnings.length} warning
                        {extraction.warnings.length === 1 ? "" : "s"}
                      </Badge>
                    )}
                  </p>
                  <p className="mt-1 text-xs text-ink-500">
                    {extraction?.created_at
                      ? `Extracted ${new Date(extraction.created_at).toLocaleString()}`
                      : "No extraction record"}
                  </p>
                </div>
              </div>
            </CardBody>
          </Card>

          <ExtractionPanel extraction={extraction} onReparse={reparse} reparsing={reparsing} />

          <QualityPanel
            resumeId={resumeId}
            quality={quality}
            loading={qualityLoading}
            onRun={runQuality}
            running={qualityRunning}
          />

          <AtsPanel
            resumeId={resumeId}
            jobs={jobs}
            analysis={ats}
            loading={atsLoading}
            running={atsRunning}
            selectedJobId={selectedJobId}
            onSelectJob={setSelectedJobId}
            onRun={() => void runAts(selectedJobId)}
            onAdhocJd={(title, description) => void runAts("adhoc", title, description)}
          />

          <RecommendationsPanel recommendations={recommendations} loading={recsLoading} />

          <ResumeEditor
            resume={parsedResume}
            fieldConfidence={fieldConfidence}
            onSave={savePatch}
            saving={savingPatch}
            onRevalidate={revalidate}
            revalidating={savingPatch}
          />
        </>
      )}

      {/* Profile */}
      <Card>
        <CardHeader title="Candidate profile" description="Extracted from your latest resume" />
        <CardBody>
          {!profile ? (
            <EmptyState
              icon="user"
              title="No parsed profile yet"
              description="Upload a resume to extract your profile. Personal facts can be set in Job Preferences."
              action={
                <Link
                  href="/preferences"
                  className="text-sm font-medium text-brand-600 hover:underline"
                >
                  Open Job Preferences →
                </Link>
              }
            />
          ) : (
            <div className="space-y-4">
              <dl className="grid gap-4 rounded-xl bg-ink-50/70 p-4 ring-1 ring-inset ring-ink-100 sm:grid-cols-4">
                {(
                  [
                    ["Name", profile.name || "—"],
                    ["Location", profile.location || "—"],
                    [
                      "Experience",
                      profile.years_experience != null
                        ? `${profile.years_experience} years`
                        : "Not detected",
                    ],
                    [
                      "Education",
                      `${profile.degree || "—"}${profile.degree_field ? ` · ${profile.degree_field}` : ""}${profile.graduation_year ? ` (${profile.graduation_year})` : ""}`,
                    ],
                  ] as [string, string][]
                ).map(([label, value]) => (
                  <div key={label}>
                    <dt className="text-[11px] font-semibold uppercase tracking-wider text-ink-400">
                      {label}
                    </dt>
                    <dd className="mt-1 text-sm font-medium text-ink-900">{value}</dd>
                  </div>
                ))}
              </dl>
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
                <p className="flex items-center gap-1.5 text-xs text-amber-700">
                  <Icon name="alert" size={13} />
                  Missing profile fields: {profile.missing_fields.join(", ")}
                </p>
              )}
              {profile.edit_hint && (
                <p className="text-xs text-ink-500">{profile.edit_hint}</p>
              )}
            </div>
          )}
        </CardBody>
      </Card>

      {/* Parsed resume */}
      <Card>
        <CardHeader title="Parsed resume preview" description="The structured JSON the agent works from" />
        <CardBody className="space-y-4">
          {resumes.length === 0 ? (
            <EmptyState
              icon="fileText"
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
                    setQuality(null);
                    setAts(null);
                    setRecommendations([]);
                  }}
                >
                  {resumes.map((r) => (
                    <option key={r.resume_id} value={r.resume_id}>
                      {r.target_role} (v{r.version}, quality {r.ats_score})
                    </option>
                  ))}
                </SelectField>
              </div>
              {selectedResume && (
                <p className="text-sm text-ink-500">
                  Resume quality score:{" "}
                  <span className="tnum font-semibold text-ink-900">
                    {selectedResume.ats_score}/100
                  </span>
                </p>
              )}
              {resumeId && parsedResume ? (
                <JsonPreview data={parsedResume} />
              ) : (
                <p className="flex items-center gap-2 text-sm text-ink-500">
                  <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
                  Loading parsed resume…
                </p>
              )}
            </>
          )}
        </CardBody>
      </Card>

      {/* Packages */}
      <Card>
        <CardHeader
          title="Application packages & document downloads"
          description="Prepare a package to generate tailored documents for one application"
        />
        <CardBody className="space-y-5">
          {apps.length === 0 ? (
            <EmptyState
              icon="layers"
              title="No application packages yet"
              description="Create an application from Recommended Jobs, then prepare it to generate tailored documents."
              action={
                <Link
                  href="/jobs/recommended"
                  className="text-sm font-medium text-brand-600 hover:underline"
                >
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
                  <Icon name="refresh" size={14} />
                  Prepare package
                </Button>
              </div>

              {reviewLoading && !review && (
                <p className="flex items-center gap-2 text-sm text-ink-500">
                  <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
                  Loading package…
                </p>
              )}

              {review && (
                <div className="space-y-5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="neutral" dot>
                      {review.application.status}
                    </Badge>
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
                    <ul className="list-inside list-disc space-y-1 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-800">
                      {review.warnings.map((warning, i) => (
                        <li key={i}>{warning}</li>
                      ))}
                    </ul>
                  )}

                  <div className="grid gap-5 lg:grid-cols-2">
                    <div>
                      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
                        Cover letter
                      </h3>
                      {review.cover_letter ? (
                        <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-xl border border-ink-200 bg-white p-4 font-sans text-sm leading-relaxed text-ink-700">
                          {review.cover_letter}
                        </pre>
                      ) : (
                        <p className="text-sm text-ink-500">Not generated yet.</p>
                      )}
                    </div>
                    <div>
                      <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
                        Tailored resume
                      </h3>
                      {review.tailored_resume ? (
                        <JsonPreview data={review.tailored_resume} />
                      ) : (
                        <p className="text-sm text-ink-500">Not generated yet.</p>
                      )}
                    </div>
                  </div>

                  {review.variant && (
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs text-ink-500">Variant approval:</span>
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
                        className="hover:bg-rose-50 hover:text-rose-600"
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
                    <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
                      Generated documents
                    </h3>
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
                            <Icon name="download" size={12} />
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
                            <Icon name="download" size={12} />
                            {label} DOCX
                          </Button>,
                        ];
                      })}
                    </div>
                  </div>

                  {review.answers.length > 0 && (
                    <div>
                      <h3 className="mb-2.5 text-xs font-semibold uppercase tracking-wider text-ink-400">
                        Application answers ({review.answers.length})
                      </h3>
                      <ul className="space-y-2.5">
                        {review.answers.map((answer) => (
                          <li
                            key={answer.question_key}
                            className="rounded-xl border border-ink-200 p-3.5"
                          >
                            <p className="text-sm font-medium text-ink-900">{answer.question}</p>
                            <p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed text-ink-700">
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
