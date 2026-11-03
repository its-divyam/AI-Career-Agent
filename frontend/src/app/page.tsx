import Image from "next/image";
import Link from "next/link";

export default function Home() {
  return (
    <div className="animate-fade-in">
      <section className="flex flex-col items-center justify-center py-16 text-center sm:py-24">
        <Image
          src="/logo.png"
          alt=""
          width={120}
          height={120}
          className="mb-6 rounded-2xl shadow-sm"
          priority
        />
        <h1 className="mb-3 text-4xl font-extrabold tracking-tight text-indigo-900 sm:text-5xl">
          Skillgraph
        </h1>
        <p className="mb-10 max-w-xl text-base text-gray-500 sm:text-lg">
          Analyze your skills, discover gaps, and match to the right careers —
          powered by AI and grounded in your real experience.
        </p>
        <div className="flex flex-col gap-3 sm:flex-row sm:gap-4">
          <Link
            href="/register"
            className="rounded-lg bg-indigo-900 px-8 py-3 font-medium text-white transition-colors hover:bg-indigo-800"
          >
            Get Started
          </Link>
          <Link
            href="/login"
            className="rounded-lg border border-gray-300 bg-white px-8 py-3 font-medium text-gray-700 transition-colors hover:bg-gray-50"
          >
            Login
          </Link>
        </div>
      </section>

      <section
        aria-labelledby="features-heading"
        className="mx-auto w-full max-w-4xl"
      >
        <h2 id="features-heading" className="sr-only">
          Features
        </h2>
        <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
          <FeatureCard
            icon="📄"
            title="Resume Analysis"
            description="Upload PDF/DOCX and get structured parsing with ATS compatibility scoring."
          />
          <FeatureCard
            icon="🎯"
            title="Skill Gap Report"
            description="See exactly which skills you have and which you need for your target role."
          />
          <FeatureCard
            icon="🔗"
            title="Job Matching"
            description="Get matched to jobs based on your skill graph, with per-resume scoring."
          />
        </div>
      </section>

      <section
        aria-labelledby="steps-heading"
        className="mx-auto mt-16 w-full max-w-3xl"
      >
        <h2 id="steps-heading" className="mb-6 text-center text-lg font-semibold">
          How it works
        </h2>
        <div className="grid grid-cols-1 gap-6 md:grid-cols-2">
          <StepCard
            number={1}
            title="Upload your resume"
            description="PDF or DOCX — parsed in seconds with LLM-powered extraction."
          />
          <StepCard
            number={2}
            title="Pick a target role"
            description="AI Engineer, Data Scientist, Backend Engineer, and more."
          />
          <StepCard
            number={3}
            title="See your skill graph"
            description="Visual breakdown of what you have vs. what you need."
          />
          <StepCard
            number={4}
            title="Apply with confidence"
            description="Match to jobs, draft applications, and track your progress."
          />
        </div>
      </section>
    </div>
  );
}

function FeatureCard({
  icon,
  title,
  description,
}: {
  icon: string;
  title: string;
  description: string;
}) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-6 shadow-sm transition-shadow hover:shadow-md">
      <div aria-hidden="true" className="mb-3 text-3xl">
        {icon}
      </div>
      <h3 className="mb-2 font-semibold text-indigo-900">{title}</h3>
      <p className="text-sm text-gray-500">{description}</p>
    </div>
  );
}

function StepCard({
  number,
  title,
  description,
}: {
  number: number;
  title: string;
  description: string;
}) {
  return (
    <div className="flex items-start gap-4 text-left">
      <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full bg-indigo-900 text-sm font-bold text-white">
        {number}
      </div>
      <div>
        <h3 className="font-semibold text-gray-900">{title}</h3>
        <p className="mt-1 text-sm text-gray-500">{description}</p>
      </div>
    </div>
  );
}
