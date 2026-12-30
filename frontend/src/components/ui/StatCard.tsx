import type { ReactNode } from "react";
import clsx from "clsx";
import { Icon, type IconName } from "@/components/ui/Icon";

type Tone = "brand" | "success" | "warning" | "danger" | "info" | "neutral";

const CHIP: Record<Tone, string> = {
  brand: "bg-brand-50 text-brand-600 ring-brand-100",
  success: "bg-emerald-50 text-emerald-600 ring-emerald-100",
  warning: "bg-amber-50 text-amber-600 ring-amber-100",
  danger: "bg-rose-50 text-rose-600 ring-rose-100",
  info: "bg-sky-50 text-sky-600 ring-sky-100",
  neutral: "bg-ink-100 text-ink-500 ring-ink-200",
};

/** KPI tile used across the dashboard, reports and analytics. */
export function StatCard({
  label,
  value,
  icon,
  tone = "brand",
  hint,
  className,
}: {
  label: string;
  value: ReactNode;
  icon?: IconName;
  tone?: Tone;
  hint?: string;
  className?: string;
}) {
  return (
    <div
      className={clsx(
        "rounded-2xl border border-ink-200 bg-white p-4 shadow-[0_1px_3px_rgba(16,24,40,0.05)] transition-shadow hover:shadow-[0_4px_12px_rgba(16,24,40,0.08)] sm:p-5",
        className
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <p className="tnum text-2xl font-semibold tracking-tight text-ink-900 sm:text-[28px]">
          {value}
        </p>
        {icon && (
          <span
            aria-hidden="true"
            className={clsx(
              "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ring-1",
              CHIP[tone]
            )}
          >
            <Icon name={icon} size={15} />
          </span>
        )}
      </div>
      <p className="mt-1 text-xs font-medium text-ink-500 sm:text-[13px]">{label}</p>
      {hint && <p className="mt-0.5 text-[11px] text-ink-400">{hint}</p>}
    </div>
  );
}
