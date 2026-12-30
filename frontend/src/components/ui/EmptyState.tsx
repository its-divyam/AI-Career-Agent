import type { ReactNode } from "react";
import { Icon, ICON_NAMES, type IconName } from "@/components/ui/Icon";
import clsx from "clsx";

export function EmptyState({
  icon = "sparkles",
  title,
  description,
  action,
  className,
}: {
  /** Icon name from the icon set, or any custom node (kept for emojis). */
  icon?: IconName | ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}) {
  const isIconName = typeof icon === "string" && ICON_NAMES.has(icon);
  return (
    <div className={clsx("flex flex-col items-center px-6 py-14 text-center", className)}>
      <div
        aria-hidden="true"
        className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-brand-50 text-brand-600 ring-1 ring-brand-100"
      >
        {isIconName ? (
          <Icon name={icon as IconName} size={22} />
        ) : (
          <span className="text-xl leading-none">{icon as ReactNode}</span>
        )}
      </div>
      <h3 className="text-sm font-semibold text-ink-900">{title}</h3>
      {description && (
        <p className="mt-1.5 max-w-sm text-sm leading-relaxed text-ink-500">{description}</p>
      )}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
