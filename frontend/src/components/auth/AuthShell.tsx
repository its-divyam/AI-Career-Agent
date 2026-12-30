import Link from "next/link";
import { Icon } from "@/components/ui/Icon";

const PERKS = [
  "ATS resume scoring and parsing in seconds",
  "Daily job discovery across free, legit sources",
  "Skill gap plans with projects and resources",
  "AI-drafted applications you approve",
];

/** Split-screen layout shared by the login and register pages. */
export function AuthShell({
  title,
  subtitle,
  children,
  footer,
}: {
  title: string;
  subtitle: string;
  children: React.ReactNode;
  footer: React.ReactNode;
}) {
  return (
    <div className="grid min-h-[calc(100vh-4rem)] lg:grid-cols-2">
      {/* Brand panel */}
      <aside className="bg-brand-mesh relative hidden flex-col justify-between bg-ink-950 p-10 lg:flex">
        <div className="relative">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs font-medium text-brand-200">
            <Icon name="sparkles" size={13} />
            AI Career Agent
          </span>
        </div>
        <div className="relative max-w-md">
          <h2 className="text-3xl font-semibold leading-tight tracking-tight text-white">
            The job hunt that runs itself — with you in control.
          </h2>
          <ul className="mt-8 space-y-4">
            {PERKS.map((perk) => (
              <li key={perk} className="flex items-start gap-3 text-sm text-ink-200">
                <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand-500/20 text-brand-300">
                  <Icon name="check" size={11} />
                </span>
                {perk}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-ink-400">
          Your documents and data are yours — delete your account and everything
          goes with it.
        </p>
      </aside>

      {/* Form panel */}
      <div className="flex items-center justify-center px-4 py-12 sm:px-8">
        <div className="w-full max-w-md animate-fade-in">
          <div className="mb-8 text-center lg:text-left">
            <h1 className="text-2xl font-semibold tracking-tight text-ink-950">{title}</h1>
            <p className="mt-1.5 text-sm text-ink-500">{subtitle}</p>
          </div>
          {children}
          <div className="mt-6 text-center text-sm text-ink-500">{footer}</div>
          <p className="mt-10 text-center lg:hidden">
            <Link href="/" className="text-xs font-medium text-brand-600 hover:underline">
              ← Back to home
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
