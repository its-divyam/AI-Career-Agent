"use client";

import { useRef, useState } from "react";
import { api } from "@/lib/api";
import type { ImportSummary } from "@/lib/api";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { SelectField, TextField } from "@/components/ui/Field";
import { Icon } from "@/components/ui/Icon";
import { useToast } from "@/components/ui/Toast";

const IMPORT_SOURCES = [
  { value: "manual", label: "Manual import" },
  { value: "email", label: "Email import" },
  { value: "linkedin", label: "LinkedIn (manual copy)" },
  { value: "naukri", label: "Naukri (manual copy)" },
  { value: "indeed", label: "Indeed (manual copy)" },
  { value: "foundit", label: "Foundit (manual copy)" },
  { value: "wellfound", label: "Wellfound (manual copy)" },
  { value: "cutshort", label: "Cutshort (manual copy)" },
];

function Summary({ summary }: { summary: ImportSummary }) {
  return (
    <div className="rounded-xl border border-brand-100 bg-brand-50/60 p-3.5">
      <div className="flex flex-wrap gap-2">
        <Badge tone="success" dot>inserted {summary.inserted}</Badge>
        <Badge tone="brand" dot>updated {summary.updated}</Badge>
        <Badge tone="neutral" dot>duplicates {summary.duplicates}</Badge>
        {summary.rejected > 0 && (
          <Badge tone="danger" dot>rejected {summary.rejected}</Badge>
        )}
      </div>
      {summary.errors.length > 0 && (
        <ul className="mt-2 list-inside list-disc space-y-0.5 text-xs text-rose-700">
          {summary.errors.slice(0, 5).map((err) => (
            <li key={err.index}>
              Row {err.index + 1}: {err.error}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function JobImportPanel({ onImported }: { onImported?: () => void }) {
  const toast = useToast();
  const csvInput = useRef<HTMLInputElement>(null);
  const emailFileInput = useRef<HTMLInputElement>(null);
  const [source, setSource] = useState("manual");
  const [title, setTitle] = useState("");
  const [company, setCompany] = useState("");
  const [location, setLocation] = useState("");
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");
  const [emailText, setEmailText] = useState("");
  const [summary, setSummary] = useState<ImportSummary | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<ImportSummary>, successMessage: string) {
    setBusy(true);
    setError("");
    try {
      const result = await action();
      setSummary(result);
      toast.success(successMessage);
      onImported?.();
      return true;
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Import failed";
      setError(msg);
      toast.error(msg);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function submitManual(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim() && !url.trim()) {
      setError("Provide a job title or a job URL.");
      return;
    }
    const ok = await run(async () => {
      const res = await api.jobs.importJob({
        source,
        title: title.trim() || null,
        company: company.trim() || null,
        location: location.trim() || null,
        url: url.trim() || null,
        description: description.trim() || null,
      });
      return {
        total: 1,
        processed: 1,
        inserted: res.status === "inserted" ? 1 : 0,
        updated: res.status === "updated" ? 1 : 0,
        duplicates: res.status === "duplicate" ? 1 : 0,
        rejected: 0,
        results: [res],
        errors: [],
      };
    }, "Job imported.");
    if (ok) {
      setTitle("");
      setCompany("");
      setLocation("");
      setUrl("");
      setDescription("");
    }
  }

  async function submitEmail(e: React.FormEvent) {
    e.preventDefault();
    if (!emailText.trim()) {
      setError("Paste job-alert email text first.");
      return;
    }
    await run(() => api.jobs.importEmail(emailText), "Email jobs parsed and imported.");
  }

  async function uploadCsv(file: File | null) {
    if (!file) return;
    await run(() => api.jobs.importCsv(file), "CSV imported.");
    if (csvInput.current) csvInput.current.value = "";
  }

  async function uploadEmailFile(file: File | null) {
    if (!file) return;
    await run(
      () => api.jobs.importEmailFile(file),
      "Email file parsed and imported."
    );
    if (emailFileInput.current) emailFileInput.current.value = "";
  }

  return (
    <Card>
      <CardHeader
        title="Import jobs (manual, CSV, email)"
        description="LinkedIn, Naukri, Indeed, Foundit, Wellfound and Cutshort have no free public APIs — import them legitimately by pasting a URL or description, uploading a CSV, or pasting job-alert emails."
        action={<Badge tone="neutral"><Icon name="shield" size={11} className="mr-0.5" />No scraping</Badge>}
      />
      <CardBody className="space-y-6">
        {error && (
          <p
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2.5 text-sm text-rose-700"
          >
            <Icon name="alert" size={14} className="mt-0.5 shrink-0" />
            {error}
          </p>
        )}
        {summary && <Summary summary={summary} />}

        <form onSubmit={submitManual} className="space-y-4">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
            <Icon name="fileText" size={14} className="text-brand-500" />
            Paste a job
          </h3>
          <div className="grid gap-4 md:grid-cols-2">
            <SelectField
              label="Import source"
              value={source}
              onChange={(e) => setSource(e.target.value)}
            >
              {IMPORT_SOURCES.map((s) => (
                <option key={s.value} value={s.value}>
                  {s.label}
                </option>
              ))}
            </SelectField>
            <TextField
              label="Job title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Optional if a readable URL is provided"
            />
            <TextField
              label="Company"
              value={company}
              onChange={(e) => setCompany(e.target.value)}
              placeholder="Optional"
            />
            <TextField
              label="Location"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="e.g. Remote, Bengaluru"
            />
          </div>
          <TextField
            label="Job URL"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://..."
          />
          <TextField
            label="Description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Paste the job description (treated as untrusted data)"
          />
          <Button type="submit" loading={busy} disabled={busy}>
            <Icon name="download" size={14} />
            Import job
          </Button>
        </form>

        <div className="grid gap-6 border-t border-ink-100 pt-6 md:grid-cols-2">
          <div className="space-y-3">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
              <Icon name="folder" size={14} className="text-brand-500" />
              Upload CSV
            </h3>
            <p className="text-xs leading-relaxed text-ink-500">
              Columns: title, company, location, description, url, source,
              external_id, salary_min, salary_max, salary_currency.
            </p>
            <label className="flex cursor-pointer items-center justify-center gap-2 rounded-xl border-2 border-dashed border-ink-300 px-4 py-6 text-sm text-ink-500 transition-colors hover:border-brand-300 hover:bg-brand-50/40">
              <Icon name="upload" size={16} className="text-brand-500" />
              Choose a CSV file
              <input
                ref={csvInput}
                type="file"
                accept=".csv,text/csv"
                aria-label="Upload jobs CSV"
                onChange={(e) => uploadCsv(e.target.files?.[0] ?? null)}
                disabled={busy}
                className="sr-only"
              />
            </label>
          </div>
          <form onSubmit={submitEmail} className="space-y-3">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-ink-900">
              <Icon name="mail" size={14} className="text-brand-500" />
              Paste job-alert email
            </h3>
            <textarea
              aria-label="Job alert email text"
              value={emailText}
              onChange={(e) => setEmailText(e.target.value)}
              rows={3}
              className="w-full rounded-lg border border-ink-300 bg-white px-3 py-2 text-sm text-ink-900 shadow-[0_1px_2px_rgba(16,24,40,0.04)] placeholder:text-ink-400 transition-colors focus:border-brand-500 focus:outline-none focus:ring-4 focus:ring-brand-500/10"
              placeholder="Paste email text or upload an exported .eml/.txt file"
            />
            <div className="flex flex-wrap items-center gap-2">
              <Button type="submit" variant="secondary" size="sm" loading={busy}>
                Import email text
              </Button>
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-ink-300 bg-white px-3 py-1.5 text-xs font-medium text-ink-600 transition-colors hover:bg-ink-50">
                <Icon name="upload" size={12} />
                Upload .eml / .txt
                <input
                  ref={emailFileInput}
                  type="file"
                  accept=".eml,.txt,text/plain,message/rfc822"
                  aria-label="Upload job alert email file"
                  onChange={(e) => uploadEmailFile(e.target.files?.[0] ?? null)}
                  disabled={busy}
                  className="sr-only"
                />
              </label>
            </div>
          </form>
        </div>
      </CardBody>
    </Card>
  );
}
