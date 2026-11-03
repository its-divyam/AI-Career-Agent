"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Card, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { PageSkeleton } from "@/components/ui/Skeleton";

interface Resume {
  resume_id: string;
  target_role: string;
  ats_score: number;
  version: number;
  created_at: string | null;
}

interface SkillGap {
  id: string;
  resume_id: string;
  target_role: string;
  have: string[];
  missing: string[];
  created_at: string | null;
}

function atsTone(score: number | null) {
  if ((score ?? 0) >= 70) return "text-emerald-600";
  if ((score ?? 0) >= 50) return "text-amber-600";
  return "text-rose-600";
}

export default function DashboardPage() {
  const router = useRouter();
  const [resumes, setResumes] = useState<Resume[]>([]);
  const [skillGaps, setSkillGaps] = useState<SkillGap[]>([]);
  const [loading, setLoading] = useState(true);

  async function loadData() {
    try {
      const [resumesData, gapsData] = await Promise.all([
        api.resume.list(),
        api.skillGap.list(),
      ]);
      setResumes(resumesData);
      setSkillGaps(gapsData);
    } catch {
      // silently fail — the empty states below still render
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
      await loadData();
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function formatDate(iso: string | null) {
    if (!iso) return "—";
    return new Date(iso).toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function getBestAts() {
    if (resumes.length === 0) return "—";
    return Math.max(...resumes.map((r) => r.ats_score ?? 0));
  }

  if (loading) {
    return <PageSkeleton label="Loading dashboard…" />;
  }

  return (
    <div className="animate-fade-in space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold">Dashboard</h1>
          <p className="mt-1 text-sm text-gray-500">
            Your resumes, skill gaps, and progress at a glance.
          </p>
        </div>
        <Link
          href="/upload"
          className="inline-flex items-center rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition-colors hover:bg-indigo-700"
        >
          + Upload Resume
        </Link>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        {[
          { label: "Resumes Uploaded", value: resumes.length, color: "text-indigo-600" },
          { label: "Skill Gaps Analyzed", value: skillGaps.length, color: "text-emerald-600" },
          { label: "Best ATS Score", value: getBestAts(), color: "text-amber-600" },
          {
            label: "Total Gaps Found",
            value: skillGaps.reduce((sum, g) => sum + (g.missing?.length ?? 0), 0),
            color: "text-rose-600",
          },
        ].map((stat) => (
          <div
            key={stat.label}
            className="rounded-xl border border-gray-200 bg-white p-5 text-center shadow-sm transition-shadow hover:shadow-md sm:p-6"
          >
            <p className={`text-3xl font-bold ${stat.color}`}>{stat.value}</p>
            <p className="mt-1 text-xs text-gray-500 sm:text-sm">{stat.label}</p>
          </div>
        ))}
      </div>

      {/* Resumes */}
      <Card>
        <CardHeader title="Resumes" />
        {resumes.length === 0 ? (
          <EmptyState
            icon="📄"
            title="No resumes uploaded yet"
            description="Upload a PDF or DOCX to get an ATS score and skill breakdown."
            action={
              <Link
                href="/upload"
                className="text-sm font-medium text-indigo-600 hover:underline"
              >
                Upload your first resume →
              </Link>
            }
          />
        ) : (
          <>
            {/* Mobile cards */}
            <ul className="divide-y md:hidden">
              {resumes.map((r) => (
                <li key={r.resume_id} className="px-5 py-4">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <p className="text-sm font-medium text-gray-900">
                        {r.target_role}
                      </p>
                      <p className="mt-0.5 text-xs text-gray-500">
                        {formatDate(r.created_at)}
                      </p>
                    </div>
                    <span className={`text-sm font-semibold ${atsTone(r.ats_score)}`}>
                      {r.ats_score ?? "—"}/100
                    </span>
                  </div>
                  <Link
                    href={`/skill-gap?resume_id=${r.resume_id}&role=${encodeURIComponent(r.target_role)}`}
                    className="mt-2 inline-block text-xs font-medium text-indigo-600 hover:underline"
                  >
                    Analyze Skills →
                  </Link>
                </li>
              ))}
            </ul>
            {/* Desktop table */}
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full">
                <thead className="border-b bg-gray-50">
                  <tr>
                    {["Target Role", "ATS Score", "Uploaded", "Actions"].map((h) => (
                      <th
                        key={h}
                        scope="col"
                        className="px-6 py-3 text-left text-sm font-medium text-gray-500"
                      >
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {resumes.map((r) => (
                    <tr key={r.resume_id} className="transition-colors hover:bg-gray-50">
                      <td className="px-6 py-3 text-sm">{r.target_role}</td>
                      <td className="px-6 py-3">
                        <span className={`text-sm font-medium ${atsTone(r.ats_score)}`}>
                          {r.ats_score ?? "—"}/100
                        </span>
                      </td>
                      <td className="px-6 py-3 text-sm text-gray-500">
                        {formatDate(r.created_at)}
                      </td>
                      <td className="px-6 py-3">
                        <Link
                          href={`/skill-gap?resume_id=${r.resume_id}&role=${encodeURIComponent(r.target_role)}`}
                          className="text-sm font-medium text-indigo-600 hover:underline"
                        >
                          Analyze Skills
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Card>

      {/* Skill gaps */}
      <Card>
        <CardHeader title="Recent Skill Gap Analyses" />
        {skillGaps.length === 0 ? (
          <EmptyState
            icon="🎯"
            title="No skill gap analyses yet"
            description="Upload a resume, then analyze it against your target role."
          />
        ) : (
          <ul className="divide-y">
            {skillGaps.map((gap) => (
              <li key={gap.id} className="px-5 py-4 transition-colors hover:bg-gray-50 sm:px-6">
                <div className="mb-2 flex items-center justify-between gap-3">
                  <span className="text-sm font-medium">{gap.target_role}</span>
                  <span className="text-xs text-gray-400">
                    {formatDate(gap.created_at)}
                  </span>
                </div>
                <div className="flex gap-4 text-xs">
                  <span className="text-emerald-600">
                    {gap.have?.length ?? 0} skills matched
                  </span>
                  <span className="text-rose-600">
                    {gap.missing?.length ?? 0} gaps found
                  </span>
                </div>
                {gap.missing && gap.missing.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {gap.missing.slice(0, 5).map((skill, i) => (
                      <Badge key={i} tone="danger">
                        {skill}
                      </Badge>
                    ))}
                    {gap.missing.length > 5 && (
                      <span className="text-xs text-gray-400">
                        +{gap.missing.length - 5} more
                      </span>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
