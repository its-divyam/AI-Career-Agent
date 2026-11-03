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
import { useToast } from "@/components/ui/Toast";

interface UploadResult {
  resume_id: string;
  parsed: Record<string, unknown>;
  ats_score: number;
  ats_flags: string[];
}

function atsTone(score: number) {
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
      <div>
        <h1 className="text-2xl font-bold">Upload Resume</h1>
        <p className="mt-1 text-sm text-gray-500">
          We parse your resume, score it for ATS friendliness, and extract your
          skills.
        </p>
      </div>

      <Card>
        <CardBody>
          <form onSubmit={handleUpload} className="space-y-6">
            <div
              {...getRootProps()}
              className={`cursor-pointer rounded-xl border-2 border-dashed p-12 text-center transition-colors ${
                isDragActive
                  ? "border-indigo-500 bg-indigo-50"
                  : "border-gray-300 hover:border-gray-400"
              }`}
            >
              <input {...getInputProps()} aria-label="Resume file" />
              {file ? (
                <div>
                  <p className="font-medium">{file.name}</p>
                  <p className="text-sm text-gray-500">
                    {(file.size / 1024).toFixed(1)} KB
                  </p>
                </div>
              ) : (
                <div>
                  <p className="text-gray-500">
                    Drag &amp; drop your resume here, or click to select
                  </p>
                  <p className="mt-1 text-xs text-gray-400">
                    PDF or DOCX, max 10MB
                  </p>
                </div>
              )}
            </div>

            <TextField
              label="Target Role"
              value={targetRole}
              onChange={(e) => setTargetRole(e.target.value)}
              placeholder="e.g. AI Engineer, Software Engineer, Data Scientist"
              hint="Used to compare your skills against the role you want."
              required
            />

            {error && (
              <p role="alert" className="text-sm text-rose-600">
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
              {loading ? "Analyzing resume..." : "Upload & Analyze"}
            </Button>
          </form>
        </CardBody>
      </Card>

      {result && (
        <Card className="animate-fade-in">
          <CardHeader
            title="Analysis Results"
            action={
              <span className={`text-2xl font-bold ${atsTone(result.ats_score)}`}>
                {result.ats_score}/100
              </span>
            }
          />
          <CardBody className="space-y-4">
            <div>
              <h3 className="mb-2 font-medium">Detected Skills</h3>
              <div className="flex flex-wrap gap-2">
                {((result.parsed.skills as string[]) || []).map((skill, i) => (
                  <Badge key={i} tone="brand">
                    {skill}
                  </Badge>
                ))}
              </div>
            </div>

            {result.ats_flags.length > 0 && (
              <div>
                <h3 className="mb-2 font-medium">ATS Flags</h3>
                <ul className="space-y-1">
                  {result.ats_flags.map((flag, i) => (
                    <li
                      key={i}
                      className="flex items-center gap-2 text-sm text-amber-700"
                    >
                      <span className="inline-block h-1.5 w-1.5 rounded-full bg-amber-500" />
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
              Analyze Skill Gap →
            </Button>
          </CardBody>
        </Card>
      )}
    </div>
  );
}
