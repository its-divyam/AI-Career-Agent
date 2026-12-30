"use client";

import clsx from "clsx";

export interface TabItem {
  key: string;
  label: string;
  count?: number;
}

/** Segmented tab strip. Keeps the native tablist/tab semantics pages rely on. */
export function Tabs({
  tabs,
  value,
  onChange,
  label,
  className,
}: {
  tabs: TabItem[];
  value: string;
  onChange: (key: string) => void;
  label: string;
  className?: string;
}) {
  return (
    <div
      role="tablist"
      aria-label={label}
      className={clsx(
        "inline-flex w-fit items-center gap-0.5 rounded-xl border border-ink-200 bg-white p-1 shadow-[0_1px_2px_rgba(16,24,40,0.04)]",
        className
      )}
    >
      {tabs.map((tab) => {
        const selected = tab.key === value;
        return (
          <button
            key={tab.key}
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onChange(tab.key)}
            className={clsx(
              "rounded-lg px-3.5 py-1.5 text-sm transition-colors",
              selected
                ? "bg-ink-900 font-medium text-white shadow-sm"
                : "text-ink-500 hover:bg-ink-100 hover:text-ink-800"
            )}
          >
            {tab.label}
            {typeof tab.count === "number" && (
              <span
                className={clsx(
                  "tnum ml-1.5 rounded-full px-1.5 py-0.5 text-[10px] font-semibold leading-none",
                  selected ? "bg-white/15 text-white" : "bg-ink-100 text-ink-500"
                )}
              >
                {tab.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
