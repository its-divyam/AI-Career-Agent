"use client";

import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { AnalyticsData } from "@/lib/api";
import { Badge } from "@/components/ui/Badge";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { StatCard } from "@/components/ui/StatCard";
import clsx from "clsx";

const BRAND = "#4f46e5";
const COLORS = ["#4f46e5", "#059669", "#d97706", "#e11d48", "#0284c7", "#7c3aed", "#64748b"];

const axisProps = {
  tick: { fontSize: 11, fill: "#697586" },
  stroke: "#cdd5df",
} as const;

const tooltipStyle = {
  borderRadius: "0.75rem",
  border: "1px solid #e3e8ef",
  boxShadow: "0 8px 24px rgba(16,24,40,0.12)",
  fontSize: 12,
} as const;

function shortDate(value: string): string {
  const parts = value.split("-");
  if (parts.length === 3) return `${parts[1]}/${parts[2]}`;
  return value;
}

function RatioCard({
  label,
  ratio,
  sampleSize,
}: {
  label: string;
  ratio: unknown;
  sampleSize?: number;
}) {
  const data = (ratio ?? {}) as {
    value?: number | null;
    percent?: number | null;
    numerator?: number;
    denominator?: number;
    sample_size?: number;
    reliable?: boolean;
  };
  const reliable = data.reliable !== false;
  return (
    <div className="rounded-2xl border border-ink-200 bg-white p-4 shadow-[0_1px_3px_rgba(16,24,40,0.05)]">
      <p className="tnum text-2xl font-semibold text-ink-900">
        {!reliable || data.percent == null ? "—" : `${data.percent}%`}
      </p>
      <p className="mt-1 text-xs font-medium text-ink-500">{label}</p>
      <p className="tnum mt-1 text-[11px] text-ink-400">
        {data.numerator ?? 0}/{data.denominator ?? 0}
        {sampleSize != null ? ` · min sample ${sampleSize}` : ""}
        {!reliable ? " · insufficient data" : ""}
      </p>
    </div>
  );
}

export function AnalyticsPanel({ data }: { data: AnalyticsData }) {
  const classificationData = Object.entries(data.match_distribution.counts)
    .filter(([, count]) => count > 0)
    .map(([name, value]) => ({ name, value }));
  const statusData = Object.entries(data.application_status_distribution.counts)
    .filter(([, count]) => count > 0)
    .map(([name, value]) => ({ name, value }));
  const conversion = (data.application_conversion ?? data.conversion ?? {}) as Record<
    string,
    unknown
  >;
  const progress = data.interview_offer_progress ?? {};
  const summary = data.summary ?? {};
  const maxGap = Math.max(1, ...data.skill_gap_frequency.slice(0, 10).map((g) => g.count));

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 sm:gap-4 md:grid-cols-4">
        <StatCard label="Matches" value={summary.matches_total ?? 0} icon="target" tone="brand" />
        <StatCard label="Applications" value={summary.applications_total ?? 0} icon="fileText" tone="info" />
        <StatCard label="Submitted" value={summary.submitted_total ?? 0} icon="briefcase" tone="success" />
        <StatCard label="Interviews" value={progress.interview ?? 0} icon="trendingUp" tone="warning" />
      </div>

      <div className="grid gap-4 md:grid-cols-3">
        <RatioCard
          label="Approval rate"
          ratio={conversion.approval_rate}
          sampleSize={conversion.min_ratio_sample as number | undefined}
        />
        <RatioCard
          label="Applied → interview"
          ratio={conversion.application_to_interview_ratio}
          sampleSize={conversion.min_ratio_sample as number | undefined}
        />
        <RatioCard
          label="Interview → offer"
          ratio={conversion.interview_to_offer_ratio}
          sampleSize={conversion.min_ratio_sample as number | undefined}
        />
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Jobs discovered over time" />
          <CardBody>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.jobs_discovered_over_time}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#eef1f5" vertical={false} />
                  <XAxis dataKey="date" tickFormatter={shortDate} {...axisProps} />
                  <YAxis allowDecimals={false} {...axisProps} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={tooltipStyle} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Line type="monotone" dataKey="discovered" stroke={BRAND} strokeWidth={2} dot={false} name="Fetched" />
                  <Line type="monotone" dataKey="unique_added" stroke="#059669" strokeWidth={2} dot={false} name="New unique" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Applications over time" />
          <CardBody>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.applications_submitted_over_time}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#eef1f5" vertical={false} />
                  <XAxis dataKey="date" tickFormatter={shortDate} {...axisProps} />
                  <YAxis allowDecimals={false} {...axisProps} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={tooltipStyle} />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Line type="monotone" dataKey="created" stroke="#0284c7" strokeWidth={2} dot={false} name="Drafts created" />
                  <Line type="monotone" dataKey="submitted" stroke="#059669" strokeWidth={2} dot={false} name="Submitted" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Match classification distribution" />
          <CardBody>
            {classificationData.length === 0 ? (
              <p className="py-8 text-center text-sm text-ink-500">
                No classified matches in this period.
              </p>
            ) : (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={classificationData}
                      dataKey="value"
                      nameKey="name"
                      outerRadius={80}
                      innerRadius={48}
                      paddingAngle={2}
                      label
                    >
                      {classificationData.map((entry, index) => (
                        <Cell key={entry.name} fill={COLORS[index % COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip contentStyle={tooltipStyle} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Application status distribution" />
          <CardBody>
            {statusData.length === 0 ? (
              <p className="py-8 text-center text-sm text-ink-500">
                No applications in this period.
              </p>
            ) : (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={statusData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#eef1f5" vertical={false} />
                    <XAxis dataKey="name" {...axisProps} />
                    <YAxis allowDecimals={false} {...axisProps} axisLine={false} tickLine={false} />
                    <Tooltip contentStyle={tooltipStyle} cursor={{ fill: "rgba(79,70,229,0.06)" }} />
                    <Bar dataKey="value" name="Applications" fill={BRAND} radius={[6, 6, 0, 0]} maxBarSize={40} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <CardHeader title="Most frequent skill gaps" />
          <CardBody>
            {data.skill_gap_frequency.length === 0 ? (
              <p className="text-sm text-ink-500">No skill-gap data yet.</p>
            ) : (
              <ul className="space-y-3">
                {data.skill_gap_frequency.slice(0, 10).map((gap) => (
                  <li key={gap.skill} className="space-y-1.5">
                    <div className="flex items-center justify-between gap-3 text-sm">
                      <span className="truncate text-ink-800">{gap.skill}</span>
                      <Badge tone="danger">{gap.count}</Badge>
                    </div>
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-ink-100">
                      <div
                        className="h-full rounded-full bg-rose-400"
                        style={{ width: `${(gap.count / maxGap) * 100}%` }}
                      />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        <Card>
          <CardHeader title="Domain distribution" />
          <CardBody>
            {data.domain_distribution.length === 0 ? (
              <p className="text-sm text-ink-500">No domain data yet.</p>
            ) : (
              <ul className="divide-y divide-ink-100 text-sm">
                {data.domain_distribution.slice(0, 10).map((domain) => (
                  <li key={domain.domain} className="flex items-center justify-between gap-3 py-2.5">
                    <span className="font-medium text-ink-800">{domain.domain}</span>
                    <span className="tnum text-xs text-ink-500">
                      {domain.matches} match{domain.matches === 1 ? "" : "es"} ·{" "}
                      {domain.applications} application{domain.applications === 1 ? "" : "s"}
                      {domain.avg_match_score != null
                        ? ` · avg ${domain.avg_match_score}%`
                        : ""}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="Source performance" />
        <CardBody className="overflow-x-auto">
          {data.source_performance.length === 0 ? (
            <p className="text-sm text-ink-500">No source activity yet.</p>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-ink-200 text-left text-[11px] uppercase tracking-wider text-ink-500">
                  <th className="py-2.5 pr-3 font-semibold">Source</th>
                  <th className="py-2.5 pr-3 font-semibold">Fetched</th>
                  <th className="py-2.5 pr-3 font-semibold">Stored</th>
                  <th className="py-2.5 pr-3 font-semibold">Matches</th>
                  <th className="py-2.5 pr-3 font-semibold">Applications</th>
                  <th className="py-2.5 pr-3 font-semibold">Submitted</th>
                  <th className="py-2.5 pr-3 font-semibold">Errors</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-100">
                {data.source_performance.map((row) => (
                  <tr key={String(row.source)}>
                    <td className="py-2.5 pr-3 font-medium text-ink-900">{String(row.source)}</td>
                    <td className="tnum py-2.5 pr-3 text-ink-700">{String(row.jobs_fetched_total ?? 0)}</td>
                    <td className="tnum py-2.5 pr-3 text-ink-700">{String(row.jobs_stored_total ?? 0)}</td>
                    <td className="tnum py-2.5 pr-3 text-ink-700">{String(row.matches ?? 0)}</td>
                    <td className="tnum py-2.5 pr-3 text-ink-700">{String(row.applications ?? 0)}</td>
                    <td className="tnum py-2.5 pr-3 text-ink-700">{String(row.submitted ?? 0)}</td>
                    <td className={clsx("tnum py-2.5 pr-3", Number(row.error_count ?? 0) > 0 ? "font-medium text-rose-600" : "text-ink-700")}>
                      {String(row.error_count ?? 0)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="Interview & offer progress" />
        <CardBody>
          <div className="grid grid-cols-3 gap-3 text-center sm:grid-cols-6">
            {(
              [
                ["Submitted", progress.submitted ?? 0],
                ["Assessment", progress.assessment ?? 0],
                ["Interview", progress.interview ?? 0],
                ["Offer", progress.offer ?? 0],
                ["Rejected", progress.rejected ?? 0],
                ["Withdrawn", progress.withdrawn ?? 0],
              ] as [string, number][]
            ).map(([label, value]) => (
              <div key={label} className="rounded-xl bg-ink-50 p-3 ring-1 ring-inset ring-ink-100">
                <p className="tnum text-lg font-semibold text-ink-900">{value}</p>
                <p className="text-[11px] font-medium text-ink-500">{label}</p>
              </div>
            ))}
          </div>
        </CardBody>
      </Card>
    </div>
  );
}
