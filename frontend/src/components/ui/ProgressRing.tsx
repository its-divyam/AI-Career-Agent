import clsx from "clsx";

function scoreTone(score: number): { stroke: string; text: string } {
  if (score >= 70) return { stroke: "#10b981", text: "text-emerald-600" };
  if (score >= 45) return { stroke: "#f59e0b", text: "text-amber-600" };
  return { stroke: "#f43f5e", text: "text-rose-600" };
}

/** Compact donut that visualises a 0–100 score (match, ATS, …). */
export function ProgressRing({
  score,
  size = 44,
  strokeWidth = 4,
  label,
  className,
}: {
  score: number | null | undefined;
  size?: number;
  strokeWidth?: number;
  label?: string;
  className?: string;
}) {
  if (score == null || Number.isNaN(score)) {
    return (
      <span className={clsx("tnum text-sm font-semibold text-ink-300", className)}>—</span>
    );
  }
  const clamped = Math.max(0, Math.min(100, score));
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const filled = (clamped / 100) * circumference;
  const tone = scoreTone(clamped);
  return (
    <span
      role="img"
      aria-label={label ?? `Score ${Math.round(clamped)} out of 100`}
      className={clsx("relative inline-flex shrink-0 items-center justify-center", className)}
    >
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#e3e8ef"
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={tone.stroke}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={`${filled} ${circumference - filled}`}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <span
        className={clsx("tnum absolute inset-0 flex items-center justify-center font-semibold", tone.text)}
        style={{ fontSize: Math.max(9, size * 0.24) }}
      >
        {Math.round(clamped)}%
      </span>
    </span>
  );
}
