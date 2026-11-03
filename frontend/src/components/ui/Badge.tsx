import type { ReactNode } from "react";
import clsx from "clsx";

type Tone = "brand" | "success" | "danger" | "warning" | "neutral";

const TONES: Record<Tone, string> = {
  brand: "bg-indigo-100 text-indigo-800",
  success: "bg-emerald-100 text-emerald-800",
  danger: "bg-rose-100 text-rose-800",
  warning: "bg-amber-100 text-amber-800",
  neutral: "bg-gray-100 text-gray-600",
};

export function Badge({
  children,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  tone?: Tone;
  className?: string;
}) {
  return (
    <span
      className={clsx(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
        TONES[tone],
        className
      )}
    >
      {children}
    </span>
  );
}
