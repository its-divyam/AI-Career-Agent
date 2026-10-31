"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { useTaskPoll } from "@/lib/useTask";

interface Application {
  application_id: string;
  status: string;
  draft_resume: Record<string, unknown> | null;
  draft_cover_letter: string | null;
  job_id: string;
  job_title: string;
  company: string | null;
  created_at: string | null;
}

const NEXT_STATUS: Record<string, { label: string; to: string; style: string } | null> = {
  drafted: { label: "Approve", to: "approved", style: "bg-indigo-600 hover:bg-indigo-700 text-white" },
  approved: { label: "Mark Applied", to: "applied", style: "bg-emerald-600 hover:bg-emerald-700 text-white" },
  applied: null,
  withdrawn: null,
};

function statusStyle(status: string) {
  switch (status) {
    case "approved": return "bg-indigo-100 text-indigo-800";
    case "applied": return "bg-emerald-100 text-emerald-800";
    case "withdrawn": return "bg-gray-100 text-gray-500";
    default: return "bg-amber-100 text-amber-800";
  }
}

export default function ApplicationsPage() {
  const router = useRouter();
  const [apps, setApps] = useState<Application[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [draftingId, setDraftingId] = useState<string | null>(null);
  const draftTask = useTaskPoll();

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (draftTask.state.status === "success") {
      setDraftingId(null);
      load().then(() => {
        const appId = (draftTask.state as { result?: { application_id?: string } }).result?.application_id;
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

  async function load() {
    setLoading(true);
    try {
      setApps(await api.applications.list());
    } catch {
      // silently fail
    } finally {
      setLoading(false);
    }
  }

  async function setStatus(id: string, status: string) {
    setError("");
    try {
      await api.applications.update(id, { status });
      await load();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Update failed");
    }
  }

  async function generateDraft(id: string) {
    setError("");
    setDraftingId(id);
    await draftTask.start(() => api.applications.draft(id));
  }

  if (loading) {
    return (
      <div className="text-center py-16">
        <div className="animate-spin w-8 h-8 border-4 border-indigo-500 border-t-transparent rounded-full mx-auto mb-4" />
        <p className="text-gray-500">Loading applications...</p>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold">Applications</h1>
        <p className="text-sm text-gray-500 mt-1">
          Generate an AI draft (cover letter + tailored skills), review it, then Approve — nothing is marked applied without you.
        </p>
      </div>

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-xl p-4 text-red-700 text-sm">
          {error}
        </div>
      )}

      {apps.length === 0 ? (
        <div className="bg-white p-12 rounded-xl shadow-sm border text-center">
          <p className="text-gray-500 mb-4">No applications yet.</p>
          <Link href="/jobs" className="text-indigo-600 hover:underline font-medium">
            Browse Jobs →
          </Link>
        </div>
      ) : (
        <div className="space-y-4">
          {apps.map((a) => {
            const next = NEXT_STATUS[a.status];
            const expanded = expandedId === a.application_id;
            const draftSkills = Array.isArray((a.draft_resume as { skills?: string[] } | null)?.skills)
              ? ((a.draft_resume as { skills: string[] }).skills)
              : [];
            return (
              <div key={a.application_id} className="bg-white rounded-xl shadow-sm border overflow-hidden">
                <div className="px-6 py-4 flex items-center justify-between gap-4">
                  <div>
                    <Link href={`/jobs/${a.job_id}`} className="text-sm font-medium hover:text-indigo-600">
                      {a.job_title}
                    </Link>
                    <p className="text-xs text-gray-500">{a.company}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className={`text-xs px-2 py-1 rounded-full ${statusStyle(a.status)}`}>
                      {a.status}
                    </span>
                    {a.status === "drafted" && (
                      <button
                        onClick={() => generateDraft(a.application_id)}
                        disabled={draftingId === a.application_id}
                        className="text-xs px-3 py-1.5 rounded-lg font-medium border border-indigo-200 text-indigo-700 hover:bg-indigo-50 disabled:opacity-50"
                      >
                        {draftingId === a.application_id
                          ? "Drafting..."
                          : a.draft_cover_letter
                            ? "Regenerate draft"
                            : "Generate draft"}
                      </button>
                    )}
                    {a.draft_cover_letter && (
                      <button
                        onClick={() => setExpandedId(expanded ? null : a.application_id)}
                        className="text-xs text-gray-500 hover:text-indigo-600"
                      >
                        {expanded ? "Hide draft" : "View draft"}
                      </button>
                    )}
                    {next && (
                      <button
                        onClick={() => setStatus(a.application_id, next.to)}
                        className={`text-xs px-3 py-1.5 rounded-lg font-medium ${next.style}`}
                      >
                        {next.label}
                      </button>
                    )}
                    {a.status !== "withdrawn" && a.status !== "applied" && (
                      <button
                        onClick={() => setStatus(a.application_id, "withdrawn")}
                        className="text-xs px-3 py-1.5 rounded-lg text-gray-500 hover:text-red-600 hover:bg-gray-100"
                      >
                        Withdraw
                      </button>
                    )}
                  </div>
                </div>
                {expanded && a.draft_cover_letter && (
                  <div className="border-t px-6 py-4 space-y-4 bg-gray-50/50">
                    <div>
                      <h3 className="text-sm font-semibold mb-2">Cover letter draft</h3>
                      <pre className="text-sm whitespace-pre-wrap font-sans text-gray-700 bg-white border rounded-lg p-4">
                        {a.draft_cover_letter}
                      </pre>
                    </div>
                    {draftSkills.length > 0 && (
                      <div>
                        <h3 className="text-sm font-semibold mb-2">Tailored skills order</h3>
                        <div className="flex flex-wrap gap-1.5">
                          {draftSkills.map((s, i) => (
                            <span
                              key={`${s}-${i}`}
                              className={`text-xs px-2 py-0.5 rounded-full ${
                                i < 3 ? "bg-indigo-100 text-indigo-700" : "bg-gray-100 text-gray-600"
                              }`}
                            >
                              {s}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
