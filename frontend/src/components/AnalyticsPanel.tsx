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

const COLORS = ["#4f46e5", "#059669", "#d97706", "#e11d48", "#0284c7", "#7c3aed", "#64748b"];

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
    <div className="rounded-xl border border-gray-200 bg-white p-4 text-center shadow-sm">
      <p className="text-2xl font-bold">
        {!reliable || data.percent == null ? "—" : `${data.percent}%`}
      </p>
      <p className="mt-1 text-xs text-gray-500">{label}</p>
      <p className="mt-1 text-[11px] text-gray-400">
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

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <div className="rounded-xl border border-gray-200 bg-white p-4 text-center shadow-sm">
          <p className="text-2xl font-bold">{summary.matches_total ?? 0}</p>
          <p className="mt-1 text-xs text-gray-500">Matches</p>
        </div>
        <div className="rounded-xl border border-gray-200 bg-white p-4 text-center shadow-sm">
          <p className="text-2xl font-bold">{summary.applications_total ?? 0}</p>
          <p className="mt-1 text-xs text-gray-500">Applications</p>
        </div>
        <div className="rounded-xl border border-gray-200 bg-white p-4 text-center shadow-sm">
          <p className="text-2xl font-bold">{summary.submitted_total ?? 0}</p>
          <p className="mt-1 text-xs text-gray-500">Submitted</p>
        </div>
        <div className="rounded-xl border border-gray-200 bg-white p-4 text-center shadow-sm">
          <p className="text-2xl font-bold">{progress.interview ?? 0}</p>
          <p className="mt-1 text-xs text-gray-500">Interviews</p>
        </div>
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

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Jobs discovered over time" />
          <CardBody>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data.jobs_discovered_over_time}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                  <XAxis dataKey="date" tickFormatter={shortDate} fontSize={11} />
                  <YAxis allowDecimals={false} fontSize={11} />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="discovered" stroke="#4f46e5" name="Fetched" />
                  <Line type="monotone" dataKey="unique_added" stroke="#059669" name="New unique" />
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
                  <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                  <XAxis dataKey="date" tickFormatter={shortDate} fontSize={11} />
                  <YAxis allowDecimals={false} fontSize={11} />
                  <Tooltip />
                  <Legend />
                  <Line type="monotone" dataKey="created" stroke="#0284c7" name="Drafts created" />
                  <Line type="monotone" dataKey="submitted" stroke="#059669" name="Submitted" />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Match classification distribution" />
          <CardBody>
            {classificationData.length === 0 ? (
              <p className="py-8 text-center text-sm text-gray-500">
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
                      label
                    >
                      {classificationData.map((entry, index) => (
                        <Cell key={entry.name} fill={COLORS[index % COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend />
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
              <p className="py-8 text-center text-sm text-gray-500">
                No applications in this period.
              </p>
            ) : (
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={statusData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                    <XAxis dataKey="name" fontSize={11} />
                    <YAxis allowDecimals={false} fontSize={11} />
                    <Tooltip />
                    <Bar dataKey="value" name="Applications" fill="#4f46e5" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </CardBody>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="Most frequent skill gaps" />
          <CardBody>
            {data.skill_gap_frequency.length === 0 ? (
              <p className="text-sm text-gray-500">No skill-gap data yet.</p>
            ) : (
              <ul className="space-y-2">
                {data.skill_gap_frequency.slice(0, 10).map((gap) => (
                  <li key={gap.skill} className="flex items-center justify-between gap-3 text-sm">
                    <span>{gap.skill}</span>
                    <Badge tone="danger">{gap.count}</Badge>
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
              <p className="text-sm text-gray-500">No domain data yet.</p>
            ) : (
              <ul className="divide-y text-sm">
                {data.domain_distribution.slice(0, 10).map((domain) => (
                  <li key={domain.domain} className="flex items-center justify-between gap-3 py-2">
                    <span>{domain.domain}</span>
                    <span className="text-xs text-gray-500">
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
            <p className="text-sm text-gray-500">No source activity yet.</p>
          ) : (
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-xs uppercase text-gray-500">
                  <th className="py-2 pr-3">Source</th>
                  <th className="py-2 pr-3">Fetched</th>
                  <th className="py-2 pr-3">Stored</th>
                  <th className="py-2 pr-3">Matches</th>
                  <th className="py-2 pr-3">Applications</th>
                  <th className="py-2 pr-3">Submitted</th>
                  <th className="py-2 pr-3">Errors</th>
                </tr>
              </thead>
              <tbody>
                {data.source_performance.map((row) => (
                  <tr key={String(row.source)} className="border-b last:border-0">
                    <td className="py-2 pr-3 font-medium">{String(row.source)}</td>
                    <td className="py-2 pr-3">{String(row.jobs_fetched_total ?? 0)}</td>
                    <td className="py-2 pr-3">{String(row.jobs_stored_total ?? 0)}</td>
                    <td className="py-2 pr-3">{String(row.matches ?? 0)}</td>
                    <td className="py-2 pr-3">{String(row.applications ?? 0)}</td>
                    <td className="py-2 pr-3">{String(row.submitted ?? 0)}</td>
                    <td className="py-2 pr-3">{String(row.error_count ?? 0)}</td>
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
            {[
              ["Submitted", progress.submitted ?? 0],
              ["Assessment", progress.assessment ?? 0],
              ["Interview", progress.interview ?? 0],
              ["Offer", progress.offer ?? 0],
              ["Rejected", progress.rejected ?? 0],
              ["Withdrawn", progress.withdrawn ?? 0],
            ].map(([label, value]) => (
              <div key={String(label)} className="rounded-lg bg-gray-50 p-3">
                <p className="text-lg font-semibold">{String(value)}</p>
                <p className="text-xs text-gray-500">{label}</p>
              </div>
            ))}
          </div>
        </CardBody>
      </Card>
    </div>
  );
}
