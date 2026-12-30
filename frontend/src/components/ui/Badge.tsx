import type { ReactNode } from "react";
import clsx from "clsx";

type Tone = "brand" | "success" | "danger" | "warning" | "neutral" | "info";

const TONES: Record<Tone, string> = {
  brand: "bg-brand-100 text-brand-800 ring-brand-600/10",
  success: "bg-emerald-100 text-emerald-800 ring-emerald-600/10",
  danger: "bg-rose-100 text-rose-800 ring-rose-600/10",
  warning: "bg-amber-100 text-amber-800 ring-amber-600/10",
  neutral: "bg-ink-100 text-ink-600 ring-ink-500/10",
  info: "bg-sky-100 text-sky-800 ring-sky-600/10",
};

const DOTS: Record<Tone, string> = {
  brand: "bg-brand-500",
  success: "bg-emerald-500",
  danger: "bg-rose-500",
  warning: "bg-amber-500",
  neutral: "bg-ink-400",
  info: "bg-sky-500",
};

export function Badge({
  children,
  tone = "neutral",
  dot = false,
  className,
}: {
  children: ReactNode;
  tone?: Tone;
  dot?: boolean;
  className?: string;
}) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset",
        TONES[tone],
        className
      )}
    >
      {dot && (
        <span aria-hidden="true" className={clsx("h-1.5 w-1.5 rounded-full", DOTS[tone])} />
      )}
      {children}
    </span>
  );
}
