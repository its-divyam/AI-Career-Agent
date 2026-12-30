"use client";

import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
} from "react";
import type { ReactNode } from "react";
import clsx from "clsx";
import { Icon, type IconName } from "@/components/ui/Icon";

type Tone = "success" | "error" | "info";

export interface ToastItem {
  id: number;
  message: string;
  tone: Tone;
}

interface ToastApi {
  show: (message: string, tone?: Tone) => void;
  success: (message: string) => void;
  error: (message: string) => void;
}

const noop: ToastApi = {
  show: () => {},
  success: () => {},
  error: () => {},
};

const ToastContext = createContext<ToastApi>(noop);

/** Safe outside a provider (renders nothing) so pages stay testable. */
export function useToast(): ToastApi {
  return useContext(ToastContext);
}

const TONES: Record<
  Tone,
  { accent: string; chip: string; icon: IconName; label: string }
> = {
  success: {
    accent: "bg-emerald-500",
    chip: "bg-emerald-50 text-emerald-600",
    icon: "checkCircle",
    label: "Success",
  },
  error: {
    accent: "bg-rose-500",
    chip: "bg-rose-50 text-rose-600",
    icon: "alert",
    label: "Error",
  },
  info: {
    accent: "bg-brand-500",
    chip: "bg-brand-50 text-brand-600",
    icon: "info",
    label: "Notice",
  },
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const show = useCallback(
    (message: string, tone: Tone = "info") => {
      const id = nextId.current++;
      setItems((prev) => [...prev, { id, message, tone }]);
      setTimeout(() => dismiss(id), 4500);
    },
    [dismiss]
  );

  const api = useMemo<ToastApi>(
    () => ({
      show,
      success: (m: string) => show(m, "success"),
      error: (m: string) => show(m, "error"),
    }),
    [show]
  );

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        aria-live="polite"
        aria-atomic="false"
        className="pointer-events-none fixed inset-x-4 bottom-4 z-[70] flex flex-col items-end gap-2 sm:inset-x-auto sm:right-6 sm:bottom-6"
      >
        {items.map((t) => {
          const tone = TONES[t.tone];
          return (
            <div
              key={t.id}
              role="status"
              className="pointer-events-auto relative flex w-full max-w-sm items-start gap-3 overflow-hidden rounded-xl border border-ink-200 bg-white px-4 py-3 pl-5 text-sm text-ink-800 shadow-lg shadow-ink-900/10 animate-slide-up"
            >
              <span
                aria-hidden="true"
                className={clsx(
                  "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full",
                  tone.chip
                )}
              >
                <Icon name={tone.icon} size={13} />
              </span>
              <p className="flex-1 pt-0.5 leading-snug">{t.message}</p>
              <button
                type="button"
                onClick={() => dismiss(t.id)}
                aria-label="Dismiss notification"
                className="shrink-0 rounded-md p-1 text-ink-400 transition-colors hover:bg-ink-100 hover:text-ink-700"
              >
                <Icon name="close" size={13} />
              </button>
              <span
                aria-hidden="true"
                className={clsx("absolute inset-y-0 left-0 w-1", tone.accent)}
              />
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}
