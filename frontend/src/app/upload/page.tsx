"use client";

import { useState, useCallback, useEffect } from "react";
import { useRouter } from "next/navigation";
import { useDropzone } from "react-dropzone";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { TextField } from "@/components/ui/Field";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { ProgressRing } from "@/components/ui/ProgressRing";
import { useToast } from "@/components/ui/Toast";
import clsx from "clsx";

interface UploadResult {
  resume_id: string;
  parsed: Record<string, unknown>;
  ats_score: number;
  ats_flags: string[];
}

function atsToneClass(score: number) {
  if (score >= 70) return "text-emerald-600";
  if (score >= 50) return "text-amber-600";
  return "text-rose-600";
}

export default function UploadPage() {
  const router = useRouter();
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [targetRole, setTargetRole] = useState("");
  const [result, setResult] = useState<UploadResult | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
    }
  }, [router]);

  const onDrop = useCallback(
    (accepted: File[]) => {
      if (accepted.length > 0) {
        setFile(accepted[0]);
        setError("");
      }
    },
    []
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: {
      "application/pdf": [".pdf"],
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document":
        [".docx"],
    },
    maxFiles: 1,
    maxSize: 10 * 1024 * 1024,
  });

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!file || !targetRole) return;

    setLoading(true);
    setError("");
    try {
      const res = await api.resume.upload(file, targetRole);
      setResult(res);
      toast.success("Resume analyzed.");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Upload failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setLoading(false);
    }
  }

  function handleAnalyzeSkillGap() {
    if (result) {
      router.push(
        `/skill-gap?resume_id=${result.resume_id}&role=${encodeURIComponent(
          targetRole
        )}`
      );
    }
  }

  return (
    <div className="mx-auto max-w-2xl animate-fade-in space-y-6">
      <PageHeader
        title="Upload resume"
        description="We parse your resume, score it for ATS friendliness, and extract your skills."
      />

      <Card>
        <CardBody>
          <form onSubmit={handleUpload} className="space-y-6">
            <div
              {...getRootProps()}
              className={clsx(
                "cursor-pointer rounded-2xl border-2 border-dashed p-10 text-center transition-colors",
                isDragActive
                  ? "border-brand-500 bg-brand-50/70"
                  : file
                    ? "border-emerald-300 bg-emerald-50/40"
                    : "border-ink-300 bg-ink-50/50 hover:border-brand-300 hover:bg-brand-50/30"
              )}
            >
              <input {...getInputProps()} aria-label="Resume file" />
              {file ? (
                <div className="flex flex-col items-center gap-2">
                  <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-emerald-100 text-emerald-600">
                    <Icon name="fileText" size={20} />
                  </span>
                  <p className="text-sm font-medium text-ink-900">{file.name}</p>
                  <p className="text-xs text-ink-500">
                    {(file.size / 1024).toFixed(1)} KB · click to replace
                  </p>
                </div>
              ) : (
                <div className="flex flex-col items-center gap-2">
                  <span
                    className={clsx(
                      "flex h-11 w-11 items-center justify-center rounded-xl transition-colors",
                      isDragActive ? "bg-brand-100 text-brand-600" : "bg-ink-100 text-ink-500"
                    )}
                  >
                    <Icon name="upload" size={20} />
                  </span>
                  <p className="text-sm font-medium text-ink-700">
                    {isDragActive
                      ? "Drop your resume here"
                      : "Drag & drop your resume here, or click to select"}
                  </p>
                  <p className="text-xs text-ink-400">PDF or DOCX, max 10MB</p>
                </div>
              )}
            </div>

            <TextField
              label="Target role"
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
              placeholder="e.g. AI Engineer, Software Engineer, Data Scientist"
              hint="Used to compare your skills against the role you want."
              required
            />

            {error && (
              <p role="alert" className="text-sm font-medium text-rose-600">
                {error}
              </p>
            )}

            <Button
              type="submit"
              size="lg"
              className="w-full"
              disabled={!file || !targetRole}
              loading={loading}
            >
              <Icon name="zap" size={15} />
              {loading ? "Analyzing resume…" : "Upload & analyze"}
            </Button>
          </form>
        </CardBody>
      </Card>

      {result && (
        <Card className="animate-fade-in">
          <CardHeader
            title="Analysis results"
            description="Structured extraction and ATS compatibility"
            action={
              <div className="flex items-center gap-2.5">
                <ProgressRing score={result.ats_score} size={44} label="ATS score" />
                <span className={clsx("tnum text-lg font-semibold", atsToneClass(result.ats_score))}>
                  {result.ats_score}/100
                </span>
              </div>
            }
          />
          <CardBody className="space-y-5">
            <div>
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
                Detected skills
              </h3>
              <div className="flex flex-wrap gap-1.5">
                {((result.parsed.skills as string[]) || []).map((skill, i) => (
                  <Badge key={i} tone="brand">
                    {skill}
                  </Badge>
                ))}
              </div>
            </div>

            {result.ats_flags.length > 0 && (
              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-ink-400">
                  ATS flags
                </h3>
                <ul className="space-y-1.5">
                  {result.ats_flags.map((flag, i) => (
                    <li key={i} className="flex items-start gap-2 text-sm text-amber-700">
                      <span className="mt-[7px] inline-block h-1.5 w-1.5 shrink-0 rounded-full bg-amber-500" />
                      {flag}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <Button
              variant="success"
              size="lg"
              className="w-full"
              onClick={handleAnalyzeSkillGap}
            >
              Analyze skill gap
              <Icon name="arrowRight" size={15} />
            </Button>
          </CardBody>
        </Card>
      )}
    </div>
  );
}
