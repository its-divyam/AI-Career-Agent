"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { Preferences } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { SelectField, TextField } from "@/components/ui/Field";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";

const WORK_MODES = [
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "Onsite" },
];
const EMPLOYMENT_TYPES = [
  { value: "full_time", label: "Full-time" },
  { value: "internship", label: "Internship" },
  { value: "part_time", label: "Part-time" },
  { value: "contract", label: "Contract" },
];
const EXPERIENCE_LEVELS = [
  { value: "internship", label: "Internship" },
  { value: "fresher", label: "Fresher" },
  { value: "entry", label: "Entry" },
  { value: "mid", label: "Mid" },
  { value: "senior", label: "Senior" },
  { value: "lead", label: "Lead" },
];
const SOURCE_OPTIONS = [
  { value: "remotive", label: "Remotive" },
  { value: "arbeitnow", label: "Arbeitnow" },
  { value: "remoteok", label: "RemoteOK" },
  { value: "adzuna", label: "Adzuna (requires API keys)" },
  { value: "manual", label: "Manual import" },
  { value: "email", label: "Email import" },
];

function splitList(value: string): string[] {
  return value
    .split(/[\n,]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function toggle(list: string[], value: string): string[] {
  return list.includes(value)
    ? list.filter((item) => item !== value)
    : [...list, value];
}

interface FormState {
  preferred_titles: string;
  domains: string;
  skills: string;
  locations: string;
  excluded_companies: string;
  excluded_keywords: string;
  salary_min: string;
  salary_max: string;
  salary_currency: string;
  freshness_days: string;
  candidate_location: string;
  work_authorization: string;
  requires_sponsorship: string;
  willing_to_relocate: string;
  availability: string;
  salary_expectation: string;
}

function toForm(p: Preferences): FormState {
  return {
    preferred_titles: (p.preferred_titles ?? []).join(", "),
    domains: (p.domains ?? []).join(", "),
    skills: (p.skills ?? []).join(", "),
    locations: (p.locations ?? []).join(", "),
    excluded_companies: (p.excluded_companies ?? []).join(", "),
    excluded_keywords: (p.excluded_keywords ?? []).join(", "),
    salary_min: p.salary_min != null ? String(p.salary_min) : "",
    salary_max: p.salary_max != null ? String(p.salary_max) : "",
    salary_currency: p.salary_currency ?? "",
    freshness_days: String(p.freshness_days ?? 30),
    candidate_location: p.candidate_location ?? "",
    work_authorization: p.work_authorization ?? "",
    requires_sponsorship:
      p.requires_sponsorship == null ? "" : String(p.requires_sponsorship),
    willing_to_relocate:
      p.willing_to_relocate == null ? "" : String(p.willing_to_relocate),
    availability: p.availability ?? "",
    salary_expectation: p.salary_expectation ?? "",
  };
}

function CheckGroup({
  label,
  options,
  selected,
  onChange,
}: {
  label: string;
  options: { value: string; label: string }[];
  selected: string[];
  onChange: (next: string[]) => void;
}) {
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium text-gray-700">{label}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => {
          const checked = selected.includes(option.value);
          return (
            <label
              key={option.value}
              className={`inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-1.5 text-sm ${
                checked
                  ? "border-indigo-300 bg-indigo-50 text-indigo-800"
                  : "border-gray-200 bg-white text-gray-600"
              }`}
            >
              <input
                type="checkbox"
                checked={checked}
                onChange={() => onChange(toggle(selected, option.value))}
                className="h-4 w-4 rounded border-gray-300 text-indigo-600"
              />
              {option.label}
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}

function BoolToggle({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (next: boolean) => void;
}) {
  return (
    <label className="flex items-center justify-between gap-4 rounded-lg border border-gray-200 px-3 py-2 text-sm">
      <span className="text-gray-700">{label}</span>
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="h-4 w-4 rounded border-gray-300 text-indigo-600"
      />
    </label>
  );
}

export default function PreferencesPage() {
  const router = useRouter();
  const toast = useToast();
  const [prefs, setPrefs] = useState<Preferences | null>(null);
  const [form, setForm] = useState<FormState | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    void (async () => {
      try {
        const data = await api.preferences.get();
        setPrefs(data);
        setForm(toForm(data));
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load preferences");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function updateForm(patch: Partial<FormState>) {
    setForm((prev) => (prev ? { ...prev, ...patch } : prev));
  }

  function updatePrefs(patch: Partial<Preferences>) {
    setPrefs((prev) => (prev ? { ...prev, ...patch } : prev));
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!prefs || !form) return;
    setSaving(true);
    setError("");
    try {
      const patch: Partial<Preferences> = {
        preferred_titles: splitList(form.preferred_titles),
        domains: splitList(form.domains),
        skills: splitList(form.skills),
        locations: splitList(form.locations),
        excluded_companies: splitList(form.excluded_companies),
        excluded_keywords: splitList(form.excluded_keywords),
        work_modes: prefs.work_modes,
        employment_types: prefs.employment_types,
        experience_levels: prefs.experience_levels,
        enabled_sources: prefs.enabled_sources,
        salary_min: form.salary_min.trim() ? Number(form.salary_min) : null,
        salary_max: form.salary_max.trim() ? Number(form.salary_max) : null,
        salary_currency: form.salary_currency.trim().toUpperCase() || null,
        freshness_days: form.freshness_days.trim()
          ? Math.max(1, Number(form.freshness_days))
          : 30,
        candidate_location: form.candidate_location.trim() || null,
        work_authorization: form.work_authorization.trim() || null,
        requires_sponsorship:
          form.requires_sponsorship === ""
            ? null
            : form.requires_sponsorship === "true",
        willing_to_relocate:
          form.willing_to_relocate === ""
            ? null
            : form.willing_to_relocate === "true",
        availability: form.availability.trim() || null,
        salary_expectation: form.salary_expectation.trim() || null,
        prioritize_recent: prefs.prioritize_recent,
        notify_excellent_matches: prefs.notify_excellent_matches,
        notify_strong_matches: prefs.notify_strong_matches,
        notify_pending_reviews: prefs.notify_pending_reviews,
        notify_deadlines: prefs.notify_deadlines,
        notify_source_failures: prefs.notify_source_failures,
        auto_discovery_enabled: prefs.auto_discovery_enabled,
      };
      const saved = await api.preferences.update(patch);
      setPrefs(saved);
      setForm(toForm(saved));
      toast.success("Job preferences saved.");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to save preferences";
      setError(msg);
      toast.error(msg);
    } finally {
      setSaving(false);
    }
  }

  async function reset() {
    if (typeof window !== "undefined" && !window.confirm("Reset all job preferences to defaults?")) {
      return;
    }
    setSaving(true);
    setError("");
    try {
      const saved = await api.preferences.reset();
      setPrefs(saved);
      setForm(toForm(saved));
      toast.success("Preferences reset to defaults.");
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to reset preferences";
      setError(msg);
      toast.error(msg);
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return <PageSkeleton label="Loading preferences…" />;
  }

  if (!prefs || !form) {
    return (
      <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
        {error || "Could not load preferences."}
      </div>
    );
  }

  return (
    <div className="animate-fade-in space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Job Preferences</h1>
        <p className="mt-1 text-sm text-gray-500">
          Control which jobs discovery collects, how eligibility is evaluated,
          and which personal facts are used for application answers.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          {error}
        </div>
      )}

      <form onSubmit={save} className="space-y-6">
        <Card>
          <CardHeader title="Roles, domains & skills" />
          <CardBody className="space-y-4">
            <div className="grid gap-4 md:grid-cols-2">
              <TextField
                label="Preferred job titles"
                value={form.preferred_titles}
                onChange={(e) => updateForm({ preferred_titles: e.target.value })}
                hint="Comma-separated, e.g. AI Engineer, ML Engineer"
              />
              <TextField
                label="Locations"
                value={form.locations}
                onChange={(e) => updateForm({ locations: e.target.value })}
                hint="Comma-separated, e.g. India, Remote"
              />
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <TextField
                label="Domains"
                value={form.domains}
                onChange={(e) => updateForm({ domains: e.target.value })}
                hint="Comma-separated"
              />
              <TextField
                label="Skills"
                value={form.skills}
                onChange={(e) => updateForm({ skills: e.target.value })}
                hint="Extra skills beyond your resume (comma-separated)"
              />
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <TextField
                label="Excluded companies"
                value={form.excluded_companies}
                onChange={(e) => updateForm({ excluded_companies: e.target.value })}
                hint="Comma-separated"
              />
              <TextField
                label="Excluded keywords"
                value={form.excluded_keywords}
                onChange={(e) => updateForm({ excluded_keywords: e.target.value })}
                hint="e.g. unpaid, commission-only"
              />
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Work mode, employment & sources" />
          <CardBody className="space-y-5">
            <CheckGroup
              label="Work modes"
              options={WORK_MODES}
              selected={prefs.work_modes}
              onChange={(next) => updatePrefs({ work_modes: next })}
            />
            <CheckGroup
              label="Employment types"
              options={EMPLOYMENT_TYPES}
              selected={prefs.employment_types}
              onChange={(next) => updatePrefs({ employment_types: next })}
            />
            <CheckGroup
              label="Experience levels"
              options={EXPERIENCE_LEVELS}
              selected={prefs.experience_levels}
              onChange={(next) => updatePrefs({ experience_levels: next })}
            />
            <CheckGroup
              label="Enabled discovery sources"
              options={SOURCE_OPTIONS}
              selected={prefs.enabled_sources}
              onChange={(next) => updatePrefs({ enabled_sources: next })}
            />
            <div className="grid gap-4 md:grid-cols-4">
              <TextField
                label="Minimum salary"
                type="number"
                min={0}
                value={form.salary_min}
                onChange={(e) => updateForm({ salary_min: e.target.value })}
              />
              <TextField
                label="Maximum salary"
                type="number"
                min={0}
                value={form.salary_max}
                onChange={(e) => updateForm({ salary_max: e.target.value })}
              />
              <TextField
                label="Currency"
                value={form.salary_currency}
                onChange={(e) => updateForm({ salary_currency: e.target.value })}
                placeholder="INR"
              />
              <TextField
                label="Freshness window (days)"
                type="number"
                min={1}
                value={form.freshness_days}
                onChange={(e) => updateForm({ freshness_days: e.target.value })}
              />
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Personal facts (used for eligibility & answers)" />
          <CardBody className="space-y-4">
            <div className="grid gap-4 md:grid-cols-2">
              <TextField
                label="Candidate location"
                value={form.candidate_location}
                onChange={(e) => updateForm({ candidate_location: e.target.value })}
                placeholder="e.g. Bengaluru, India"
              />
              <TextField
                label="Work authorization"
                value={form.work_authorization}
                onChange={(e) => updateForm({ work_authorization: e.target.value })}
                placeholder="e.g. Authorized to work in India"
              />
              <SelectField
                label="Requires visa sponsorship?"
                value={form.requires_sponsorship}
                onChange={(e) =>
                  updateForm({ requires_sponsorship: e.target.value })
                }
              >
                <option value="">Not specified</option>
                <option value="true">Yes</option>
                <option value="false">No</option>
              </SelectField>
              <SelectField
                label="Willing to relocate?"
                value={form.willing_to_relocate}
                onChange={(e) =>
                  updateForm({ willing_to_relocate: e.target.value })
                }
              >
                <option value="">Not specified</option>
                <option value="true">Yes</option>
                <option value="false">No</option>
              </SelectField>
              <TextField
                label="Availability"
                value={form.availability}
                onChange={(e) => updateForm({ availability: e.target.value })}
                placeholder="e.g. 2 weeks notice"
              />
              <TextField
                label="Salary expectation"
                value={form.salary_expectation}
                onChange={(e) => updateForm({ salary_expectation: e.target.value })}
                placeholder="e.g. 12 LPA"
              />
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Automation & notifications" />
          <CardBody className="grid gap-3 md:grid-cols-2">
            <BoolToggle
              label="Auto discovery enabled"
              checked={prefs.auto_discovery_enabled}
              onChange={(next) => updatePrefs({ auto_discovery_enabled: next })}
            />
            <BoolToggle
              label="Prioritize recent jobs"
              checked={prefs.prioritize_recent}
              onChange={(next) => updatePrefs({ prioritize_recent: next })}
            />
            <BoolToggle
              label="Notify on excellent matches"
              checked={prefs.notify_excellent_matches}
              onChange={(next) => updatePrefs({ notify_excellent_matches: next })}
            />
            <BoolToggle
              label="Notify on strong matches"
              checked={prefs.notify_strong_matches}
              onChange={(next) => updatePrefs({ notify_strong_matches: next })}
            />
            <BoolToggle
              label="Notify on pending reviews"
              checked={prefs.notify_pending_reviews}
              onChange={(next) => updatePrefs({ notify_pending_reviews: next })}
            />
            <BoolToggle
              label="Notify on upcoming deadlines"
              checked={prefs.notify_deadlines}
              onChange={(next) => updatePrefs({ notify_deadlines: next })}
            />
            <BoolToggle
              label="Notify on source failures"
              checked={prefs.notify_source_failures}
              onChange={(next) => updatePrefs({ notify_source_failures: next })}
            />
          </CardBody>
        </Card>

        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" loading={saving} disabled={saving}>
            Save preferences
          </Button>
          <Button
            type="button"
            variant="secondary"
            onClick={reset}
            disabled={saving}
          >
            Reset to defaults
          </Button>
        </div>
      </form>
    </div>
  );
}
