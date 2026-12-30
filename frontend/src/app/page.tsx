import Link from "next/link";
import { Icon, type IconName } from "@/components/ui/Icon";

const FEATURES: { icon: IconName; title: string; description: string }[] = [
  {
    icon: "fileText",
    title: "Resume intelligence",
    description:
      "Upload a PDF or DOCX and get structured parsing, an ATS compatibility score and a clean skill profile in seconds.",
  },
  {
    icon: "crosshair",
    title: "Skill gap analysis",
    description:
      "See exactly what you have versus what your target role needs — with project ideas, resources and interview questions for every gap.",
  },
  {
    icon: "radar",
    title: "Daily job discovery",
    description:
      "Agentic discovery pulls fresh roles from Remotive, Arbeitnow, RemoteOK and Adzuna, deduplicates them and checks eligibility automatically.",
  },
  {
    icon: "target",
    title: "Explainable matching",
    description:
      "Every job is ranked with a suitability score, match reasons and skill gaps — so you always know why a role surfaced.",
  },
  {
    icon: "layers",
    title: "Application packages",
    description:
      "AI drafts cover letters and tailored resume variants. You review, approve and download PDF or DOCX — nothing is sent without you.",
  },
  {
    icon: "chart",
    title: "Progress analytics",
    description:
      "Daily summaries, weekly reports and conversion analytics show what is working — from discovery to interview.",
  },
];

const STEPS: { title: string; description: string }[] = [
  {
    title: "Upload your resume",
    description:
      "PDF or DOCX — parsed in seconds with LLM-powered extraction and scored for ATS friendliness.",
  },
  {
    title: "Pick a target role",
    description:
      "AI Engineer, Data Scientist, Backend Engineer — set titles, locations and salary in preferences.",
  },
  {
    title: "Let the agent work",
    description:
      "Daily discovery collects fresh jobs, checks eligibility and ranks them against your skill graph.",
  },
  {
    title: "Review and apply",
    description:
      "Approve AI-drafted applications, download tailored documents and track everything to interview.",
  },
];

const STATS: { value: string; label: string }[] = [
  { value: "4+", label: "Live job sources" },
  { value: "100%", label: "Human-approved applications" },
  { value: "Daily", label: "Discovery & digests" },
  { value: "ATS", label: "Resume scoring built in" },
];

export default function Home() {
  return (
    <div className="animate-fade-in">
      {/* ------------------------------------------------------------ hero */}
      <section className="relative overflow-hidden">
        <div aria-hidden="true" className="bg-brand-mesh absolute inset-0" />
        <div
          aria-hidden="true"
          className="absolute inset-x-0 bottom-0 h-40 bg-gradient-to-t from-white to-transparent"
        />
        <div className="relative mx-auto max-w-6xl px-4 pb-20 pt-16 sm:px-6 sm:pt-24">
          <div className="mx-auto max-w-3xl text-center">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-brand-200 bg-white/70 px-3 py-1 text-xs font-medium text-brand-700 shadow-sm backdrop-blur">
              <Icon name="sparkles" size={13} />
              AI-powered career automation
            </span>
            <h1 className="mt-6 text-4xl font-semibold tracking-tight text-ink-950 sm:text-6xl sm:leading-[1.08]">
              Your career agent,
              <br />
              <span className="bg-gradient-to-r from-brand-600 to-violet-500 bg-clip-text text-transparent">
                working while you sleep
              </span>
            </h1>
            <p className="mx-auto mt-5 max-w-xl text-base leading-relaxed text-ink-500 sm:text-lg">
              Skillgraph analyzes your resume, maps your skill gaps, discovers
              matching jobs every morning and drafts applications for your
              review — grounded in your real experience.
            </p>
            <div className="mt-9 flex flex-col items-center justify-center gap-3 sm:flex-row">
              <Link
                href="/register"
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-brand-600 px-7 py-3 text-sm font-medium text-white shadow-lg shadow-brand-600/25 transition-all hover:bg-brand-700 hover:shadow-brand-700/25 sm:w-auto"
              >
                Get started free
                <Icon name="arrowRight" size={15} />
              </Link>
              <Link
                href="/login"
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-ink-300 bg-white/80 px-7 py-3 text-sm font-medium text-ink-700 shadow-sm backdrop-blur transition-colors hover:bg-white sm:w-auto"
              >
                Login
              </Link>
            </div>
            <p className="mt-4 text-xs text-ink-400">
              No credit card. Your data stays yours — delete it anytime.
            </p>
          </div>

          {/* Product preview */}
          <div className="relative mx-auto mt-14 max-w-4xl sm:mt-16">
            <div className="overflow-hidden rounded-2xl border border-ink-200 bg-white shadow-2xl shadow-ink-900/10">
              <div className="flex items-center gap-1.5 border-b border-ink-100 bg-ink-50/80 px-4 py-2.5">
                <span className="h-2.5 w-2.5 rounded-full bg-rose-400" />
                <span className="h-2.5 w-2.5 rounded-full bg-amber-400" />
                <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" />
                <span className="ml-3 rounded-md bg-white px-2.5 py-0.5 text-[10px] font-medium text-ink-400 ring-1 ring-ink-200">
                  app.skillgraph.dev/dashboard
                </span>
              </div>
              <div className="grid grid-cols-12">
                <div aria-hidden="true" className="hidden col-span-3 flex-col gap-2 border-r border-ink-100 bg-ink-950 p-4 sm:flex">
                  {[...Array(7)].map((_, i) => (
                    <div
                      key={i}
                      className={`h-6 rounded-md ${i === 0 ? "bg-white/15" : "bg-white/5"}`}
                    />
                  ))}
                </div>
                <div className="col-span-12 space-y-3 p-4 sm:col-span-9 sm:p-5">
                  <div className="grid grid-cols-3 gap-3">
                    {[
                      ["18", "New jobs today", "bg-brand-50 text-brand-600"],
                      ["6", "Excellent matches", "bg-emerald-50 text-emerald-600"],
                      ["3", "Awaiting review", "bg-amber-50 text-amber-600"],
                    ].map(([value, label, tone]) => (
                      <div key={label} className="rounded-xl border border-ink-100 p-3">
                        <p className={`tnum inline-flex rounded-md px-1.5 text-lg font-semibold ${tone}`}>
                          {value}
                        </p>
                        <p className="mt-1 truncate text-[10px] font-medium text-ink-400">
                          {label}
                        </p>
                      </div>
                    ))}
                  </div>
                  <div className="space-y-2 rounded-xl border border-ink-100 p-3">
                    {[
                      ["Senior ML Engineer", "Nexlify · Remote", 92, "bg-emerald-500"],
                      ["AI Platform Engineer", "Northwind · Berlin", 84, "bg-emerald-500"],
                      ["Data Scientist", "Corelab · Bengaluru", 71, "bg-amber-500"],
                    ].map(([title, meta, score, bar]) => (
                      <div key={title as string} className="flex items-center gap-3">
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-xs font-medium text-ink-800">{title}</p>
                          <p className="truncate text-[10px] text-ink-400">{meta}</p>
                          <div className="mt-1.5 h-1 w-full overflow-hidden rounded-full bg-ink-100">
                            <div className={`h-full rounded-full ${bar}`} style={{ width: `${score}%` }} />
                          </div>
                        </div>
                        <span className="tnum text-xs font-semibold text-ink-700">{score}%</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* ----------------------------------------------------------- stats */}
      <section className="border-y border-ink-100 bg-white">
        <div className="mx-auto grid max-w-6xl grid-cols-2 gap-6 px-4 py-10 sm:px-6 md:grid-cols-4">
          {STATS.map((stat) => (
            <div key={stat.label} className="text-center">
              <p className="tnum text-2xl font-semibold tracking-tight text-ink-900">
                {stat.value}
              </p>
              <p className="mt-1 text-xs font-medium text-ink-500">{stat.label}</p>
            </div>
          ))}
        </div>
      </section>

      {/* -------------------------------------------------------- features */}
      <section id="features" aria-labelledby="features-heading" className="mx-auto max-w-6xl scroll-mt-20 px-4 py-20 sm:px-6">
        <div className="mx-auto max-w-2xl text-center">
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-brand-600">
            Everything in one agent
          </p>
          <h2 id="features-heading" className="mt-3 text-3xl font-semibold tracking-tight text-ink-950">
            From resume to interview, on autopilot
          </h2>
          <p className="mt-3 text-base leading-relaxed text-ink-500">
            Six connected capabilities that turn a static resume into an
            always-on job hunt.
          </p>
        </div>
        <div className="mt-12 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((feature) => (
            <div
              key={feature.title}
              className="group rounded-2xl border border-ink-200 bg-white p-6 shadow-[0_1px_3px_rgba(16,24,40,0.05)] transition-all hover:-translate-y-0.5 hover:shadow-[0_12px_32px_rgba(16,24,40,0.10)]"
            >
              <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-600 ring-1 ring-brand-100 transition-colors group-hover:bg-brand-600 group-hover:text-white">
                <Icon name={feature.icon} size={19} />
              </div>
              <h3 className="text-[15px] font-semibold text-ink-900">{feature.title}</h3>
              <p className="mt-2 text-sm leading-relaxed text-ink-500">
                {feature.description}
              </p>
            </div>
          ))}
        </div>
      </section>

      {/* ------------------------------------------------------ how it works */}
      <section id="how" aria-labelledby="steps-heading" className="border-t border-ink-100 bg-white">
        <div className="mx-auto max-w-6xl scroll-mt-20 px-4 py-20 sm:px-6">
          <div className="mx-auto max-w-2xl text-center">
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-brand-600">
              How it works
            </p>
            <h2 id="steps-heading" className="mt-3 text-3xl font-semibold tracking-tight text-ink-950">
              Four steps to a running start
            </h2>
          </div>
          <ol className="mt-12 grid grid-cols-1 gap-8 md:grid-cols-4">
            {STEPS.map((step, i) => (
              <li key={step.title} className="relative">
                {i < STEPS.length - 1 && (
                  <span
                    aria-hidden="true"
                    className="absolute left-6 top-6 hidden h-px w-[calc(100%-1rem)] border-t border-dashed border-ink-300 md:block"
                  />
                )}
                <span className="relative z-10 flex h-12 w-12 items-center justify-center rounded-xl bg-ink-950 text-sm font-semibold text-white shadow-md">
                  {i + 1}
                </span>
                <h3 className="mt-4 text-[15px] font-semibold text-ink-900">{step.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-ink-500">
                  {step.description}
                </p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* ------------------------------------------------------------- CTA */}
      <section className="mx-auto max-w-6xl px-4 py-20 sm:px-6">
        <div className="bg-brand-mesh relative overflow-hidden rounded-3xl border border-brand-100 px-6 py-14 text-center sm:px-12">
          <h2 className="text-2xl font-semibold tracking-tight text-ink-950 sm:text-3xl">
            Stop scrolling job boards.
          </h2>
          <p className="mx-auto mt-3 max-w-xl text-base text-ink-600">
            Let your agent discover, rank and draft — you stay the decision
            maker. Set up in under two minutes.
          </p>
          <Link
            href="/register"
            className="mt-8 inline-flex items-center gap-2 rounded-lg bg-brand-600 px-7 py-3 text-sm font-medium text-white shadow-lg shadow-brand-600/25 transition-colors hover:bg-brand-700"
          >
            Create your workspace
            <Icon name="arrowRight" size={15} />
          </Link>
        </div>
      </section>

      {/* ---------------------------------------------------------- footer */}
      <footer className="border-t border-ink-100 bg-white">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-4 px-4 py-8 sm:flex-row sm:px-6">
          <p className="text-xs text-ink-400">
            © {new Date().getFullYear()} Skillgraph · AI Career Agent
          </p>
          <p className="text-xs text-ink-400">
            Applications are always reviewed by you before anything is sent.
          </p>
        </div>
      </footer>
    </div>
  );
}
