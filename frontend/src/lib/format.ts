export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatDay(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
  });
}

export function formatSalary(
  min: number | null | undefined,
  max: number | null | undefined,
  currency?: string | null
): string | null {
  if (min == null && max == null) return null;
  const fmt = (n: number) => Math.round(n).toLocaleString("en-US");
  const suffix = currency ? ` ${currency}` : "";
  if (min != null && max != null) {
    return `${fmt(min)}–${fmt(max)}${suffix}`;
  }
  return min != null ? `From ${fmt(min)}${suffix}` : `Up to ${fmt(max!)}${suffix}`;
}

export function scoreColor(score: number | null | undefined): string {
  const value = score ?? 0;
  if (value >= 80) return "text-emerald-600";
  if (value >= 65) return "text-emerald-700";
  if (value >= 45) return "text-amber-600";
  return "text-rose-600";
}

export function classificationTone(
  classification: string | null | undefined
): "success" | "brand" | "warning" | "danger" | "neutral" {
  switch ((classification || "").toLowerCase()) {
    case "excellent match":
      return "success";
    case "strong match":
      return "brand";
    case "moderate match":
      return "warning";
    case "ineligible":
      return "danger";
    case "needs review":
      return "warning";
    default:
      return "neutral";
  }
}

export function eligibilityTone(
  status: string | null | undefined
): "success" | "warning" | "danger" | "neutral" {
  switch ((status || "").toLowerCase()) {
    case "meets":
    case "eligible":
      return "success";
    case "needs_review":
      return "warning";
    case "ineligible":
    case "does_not_meet":
      return "danger";
    default:
      return "neutral";
  }
}

export function statusTone(
  status: string
): "warning" | "brand" | "success" | "neutral" | "danger" {
  switch (status) {
    case "approved":
      return "brand";
    case "applied":
    case "offer":
      return "success";
    case "interview":
    case "assessment":
      return "brand";
    case "rejected":
      return "danger";
    case "withdrawn":
    case "archived":
      return "neutral";
    default:
      return "warning";
  }
}
