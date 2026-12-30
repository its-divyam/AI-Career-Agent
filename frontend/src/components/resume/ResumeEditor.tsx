"use client";

import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { Icon } from "@/components/ui/Icon";
import { useEffect, useState } from "react";

export interface EditableResume {
  contact?: {
    name?: string | null;
    email?: string | null;
    phone?: string | null;
    location?: string | null;
  } | null;
  summary?: string | null;
  skills: string[];
  skills_detailed?: {
    canonical_name: string;
    verified: boolean;
    confidence: number;
    evidence_kind: string;
  }[];
  parsing_meta?: {
    field_confidence?: Record<string, number>;
  };
}

export interface ExtractionPatchBody {
  contact?: { name?: string; email?: string; phone?: string; location?: string };
  summary?: string;
  skills?: string[];
}

function confidenceTone(confidence: number | undefined): {
  ring: string;
  badge: "success" | "warning" | "danger" | "neutral";
  label: string;
} {
  if (confidence == null) return { ring: "", badge: "neutral", label: "" };
  if (confidence >= 0.75) return { ring: "", badge: "success", label: "verified" };
  if (confidence >= 0.5) return { ring: "ring-1 ring-amber-300", badge: "warning", label: "check" };
  return { ring: "ring-1 ring-rose-300", badge: "danger", label: "low confidence" };
}

/** Editable extracted fields; low-confidence fields are highlighted so the
 *  user knows what to verify. Corrections are audited server-side. */
export function ResumeEditor({
  resume,
  fieldConfidence,
  onSave,
  saving,
  onRevalidate,
  revalidating,
}: {
  resume: EditableResume | null;
  fieldConfidence: Record<string, number>;
  onSave: (patch: ExtractionPatchBody) => void;
  saving: boolean;
  onRevalidate: () => void;
  revalidating: boolean;
}) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [location, setLocation] = useState("");
  const [summary, setSummary] = useState("");
  const [skills, setSkills] = useState<string[]>([]);
  const [newSkill, setNewSkill] = useState("");
  const [hydratedFor, setHydratedFor] = useState<string | null>(null);

  const resumeKey = resume ? `${resume.contact?.name ?? ""}-${resume.skills?.length ?? 0}` : null;

  useEffect(() => {
    if (!resume || resumeKey === hydratedFor) return;
    setName(resume.contact?.name ?? "");
    setEmail(resume.contact?.email ?? "");
    setPhone(resume.contact?.phone ?? "");
    setLocation(resume.contact?.location ?? "");
    setSummary(resume.summary ?? "");
    setSkills(resume.skills ?? []);
    setHydratedFor(resumeKey);
  }, [resume, resumeKey, hydratedFor]);

  if (!resume) return null;

  function save() {
    const patch: ExtractionPatchBody = {};
    const contact: ExtractionPatchBody["contact"] = {};
    if (name !== (resume?.contact?.name ?? "")) contact.name = name;
    if (email !== (resume?.contact?.email ?? "")) contact.email = email;
    if (phone !== (resume?.contact?.phone ?? "")) contact.phone = phone;
    if (location !== (resume?.contact?.location ?? "")) contact.location = location;
    if (Object.keys(contact).length) patch.contact = contact;
    if (summary !== (resume?.summary ?? "")) patch.summary = summary;
    if (JSON.stringify(skills) !== JSON.stringify(resume?.skills ?? [])) patch.skills = skills;
    onSave(patch);
  }

  const dirty =
    name !== (resume.contact?.name ?? "") ||
    email !== (resume.contact?.email ?? "") ||
    phone !== (resume.contact?.phone ?? "") ||
    location !== (resume.contact?.location ?? "") ||
    summary !== (resume.summary ?? "") ||
    JSON.stringify(skills) !== JSON.stringify(resume.skills ?? []);

  function addSkill() {
    const value = newSkill.trim();
    if (!value) return;
    if (!skills.some((s) => s.toLowerCase() === value.toLowerCase())) {
      setSkills([...skills, value]);
    }
    setNewSkill("");
  }

  const fieldCls =
    "w-full rounded-lg border border-ink-200 px-3 py-2 text-sm focus:border-brand-400 focus:outline-none";

  return (
    <Card>
      <CardHeader
        title="Correct extracted fields"
        description="Your corrections are trusted and kept in an audit trail; low-confidence fields are highlighted"
        action={
          <div className="flex gap-2">
            <Button size="sm" variant="ghost" onClick={onRevalidate} loading={revalidating}>
              <Icon name="refresh" size={13} />
              Revalidate
            </Button>
            <Button size="sm" onClick={save} loading={saving} disabled={!dirty}>
              Save corrections
            </Button>
          </div>
        }
      />
      <CardBody className="space-y-4" data-testid="resume-editor">
        <div className="grid gap-3 sm:grid-cols-2">
          <label className={`block rounded-lg p-1 ${confidenceTone(fieldConfidence.name).ring}`}>
            <span className="mb-1 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-ink-400">
              Name
              <ConfidenceBadge value={fieldConfidence.name} />
            </span>
            <input className={fieldCls} value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className={`block rounded-lg p-1 ${confidenceTone(fieldConfidence.email).ring}`}>
            <span className="mb-1 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-ink-400">
              Email
              <ConfidenceBadge value={fieldConfidence.email} />
            </span>
            <input
              className={fieldCls}
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label className={`block rounded-lg p-1 ${confidenceTone(fieldConfidence.phone).ring}`}>
            <span className="mb-1 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-ink-400">
              Phone
              <ConfidenceBadge value={fieldConfidence.phone} />
            </span>
            <input className={fieldCls} value={phone} onChange={(e) => setPhone(e.target.value)} />
          </label>
          <label className={`block rounded-lg p-1 ${confidenceTone(fieldConfidence.location).ring}`}>
            <span className="mb-1 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-ink-400">
              Location
              <ConfidenceBadge value={fieldConfidence.location} />
            </span>
            <input
              className={fieldCls}
              value={location}
              onChange={(e) => setLocation(e.target.value)}
            />
          </label>
        </div>

        <label className={`block rounded-lg p-1 ${confidenceTone(fieldConfidence.summary).ring}`}>
          <span className="mb-1 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-ink-400">
            Professional summary
            <ConfidenceBadge value={fieldConfidence.summary} />
          </span>
          <textarea
            className={`${fieldCls} h-20`}
            value={summary}
            onChange={(e) => setSummary(e.target.value)}
          />
        </label>

        <div className={`rounded-lg p-1 ${confidenceTone(fieldConfidence.skills).ring}`}>
          <span className="mb-1.5 flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-ink-400">
            Skills
            <ConfidenceBadge value={fieldConfidence.skills} />
          </span>
          <div className="flex flex-wrap gap-1.5" data-testid="editor-skills">
            {skills.map((skill) => (
              <span
                key={skill}
                className="inline-flex items-center gap-1 rounded-full bg-brand-100 px-2.5 py-0.5 text-xs font-medium text-brand-800"
              >
                {skill}
                <button
                  type="button"
                  aria-label={`Remove ${skill}`}
                  className="text-brand-600 hover:text-brand-900"
                  onClick={() => setSkills(skills.filter((s) => s !== skill))}
                >
                  <Icon name="x" size={11} />
                </button>
              </span>
            ))}
          </div>
          <div className="mt-2 flex gap-2">
            <input
              className={`${fieldCls} max-w-xs`}
              placeholder="Add a skill you actually have…"
              value={newSkill}
              onChange={(e) => setNewSkill(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addSkill();
                }
              }}
            />
            <Button size="sm" variant="secondary" onClick={addSkill}>
              <Icon name="plus" size={12} />
              Add
            </Button>
          </div>
        </div>
      </CardBody>
    </Card>
  );
}

function ConfidenceBadge({ value }: { value: number | undefined }) {
  if (value == null) return null;
  const tone = confidenceTone(value);
  return (
    <Badge tone={tone.badge}>
      {tone.label === "verified" ? "high" : tone.label === "check" ? "medium" : "low"}{" "}
      {Math.round(value * 100)}%
    </Badge>
  );
}

export default ResumeEditor;
