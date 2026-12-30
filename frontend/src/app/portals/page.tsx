"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { api, type PortalConnection } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";

const STATUS_META: Record<
  string,
  { label: string; tone: "success" | "brand" | "warning" | "danger" | "neutral" }
> = {
  connected: { label: "Connected", tone: "success" },
  connected_no_job_access: {
    label: "Connected — identity only",
    tone: "brand",
  },
  pending_authorization: { label: "Pending provider approval", tone: "warning" },
  not_connected: { label: "Not connected", tone: "neutral" },
  disconnected: { label: "Disconnected", tone: "neutral" },
  error: { label: "Error", tone: "danger" },
};

export default function PortalsPage() {
  const router = useRouter();
  const toast = useToast();
  const [portals, setPortals] = useState<PortalConnection[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const data = await api.portals.list();
      setPortals(data.portals);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to load connected portals");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    void load();
  }, [router, load]);

  async function connect(provider: string) {
    setBusy(provider);
    try {
      const res = await api.portals.connect(provider);
      if (res.authorization_url) {
        // Official OAuth redirect — the user authorizes on the provider's
        // own site; we never see their credentials.
        window.location.href = res.authorization_url;
        return;
      }
      toast.success(res.reason || `${provider} is awaiting provider authorization.`);
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Connect failed");
    } finally {
      setBusy(null);
    }
  }

  async function disconnect(provider: string) {
    setBusy(provider);
    try {
      await api.portals.disconnect(provider);
      toast.success("Disconnected. Stored tokens were removed.");
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Disconnect failed");
    } finally {
      setBusy(null);
    }
  }

  async function refreshToken(provider: string) {
    setBusy(provider);
    try {
      await api.portals.refresh(provider);
      toast.success("Access token refreshed.");
      await load();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Refresh failed");
      await load();
    } finally {
      setBusy(null);
    }
  }

  if (loading) {
    return <PageSkeleton label="Loading connected portals…" />;
  }

  return (
    <div className="animate-fade-in space-y-6">
      <PageHeader
        title="Connected portals"
        description="Official account connections for job platforms. Connections use OAuth on the provider's own site — we never ask for portal passwords, and a connection only grants what the provider actually allows."
        actions={
          <Link
            href="/jobs/import"
            className="inline-flex items-center gap-1.5 rounded-lg border border-ink-300 bg-white px-4 py-2 text-sm font-medium text-ink-700 shadow-sm transition-colors hover:bg-ink-50"
          >
            <Icon name="upload" size={14} />
            Import jobs manually
          </Link>
        }
      />

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700"
        >
          <Icon name="alert" size={15} className="mt-0.5 shrink-0" />
          {error}
        </div>
      )}

      {portals.length === 0 ? (
        <Card>
          <CardBody>
            <EmptyState
              icon="globe"
              title="No portal integrations configured"
              description="Adapters awaiting provider approval will appear here with their status. Manual and email imports work today without any connection."
              action={
                <Link href="/jobs/import" className="text-sm font-medium text-brand-600 hover:underline">
                  Open job import →
                </Link>
              }
            />
          </CardBody>
        </Card>
      ) : (
        <div className="space-y-4" data-testid="portal-list">
          {portals.map((portal) => {
            const meta = STATUS_META[portal.status] ?? STATUS_META.not_connected;
            const isLinkedIn = portal.provider === "linkedin";
            return (
              <div key={portal.provider} data-testid={`portal-${portal.provider}`}>
              <Card>
                <CardHeader
                  title={portal.label}
                  description={portal.approval_requirement}
                  action={
                    <div className="flex flex-wrap items-center gap-2">
                      {portal.connected && (
                        <Button
                          size="sm"
                          variant="ghost"
                          loading={busy === portal.provider}
                          onClick={() => void refreshToken(portal.provider)}
                        >
                          <Icon name="refresh" size={13} />
                          Refresh token
                        </Button>
                      )}
                      {portal.connected ? (
                        <Button
                          size="sm"
                          variant="danger"
                          loading={busy === portal.provider}
                          onClick={() => void disconnect(portal.provider)}
                        >
                          Disconnect
                        </Button>
                      ) : (
                        <Button
                          size="sm"
                          loading={busy === portal.provider}
                          onClick={() => void connect(portal.provider)}
                        >
                          Connect
                        </Button>
                      )}
                    </div>
                  }
                />
                <CardBody className="space-y-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={meta.tone} dot>
                      {meta.label}
                    </Badge>
                    {portal.status === "connected_no_job_access" && (
                      <Badge tone="neutral">No job sync — see note</Badge>
                    )}
                  </div>

                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(portal.capabilities).map(([cap, supported]) => (
                      <span key={cap} data-testid={`capability-${portal.provider}-${cap}`}>
                        <Badge tone={supported ? "success" : "neutral"}>
                          {supported ? "✓" : "✕"} {cap.replace(/_/g, " ")}
                        </Badge>
                      </span>
                    ))}
                  </div>

                  {portal.status === "connected_no_job_access" && (
                    <p className="rounded-xl border border-sky-200 bg-sky-50 p-3 text-xs text-sky-800">
                      Authorization succeeded, but this provider does not grant job-search
                      or saved-job data to standard accounts — so nothing is being
                      synchronized. Manual import and job-alert email import remain the
                      way to bring {portal.label} listings into Skillgraph.
                    </p>
                  )}
                  {portal.status === "pending_authorization" && (
                    <p className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
                      Awaiting provider approval — the adapter is implemented and will
                      activate automatically once a partner program is available. No jobs
                      are fetched or faked in the meantime.
                    </p>
                  )}
                  {portal.sync_note && portal.connected && (
                    <p className="text-xs text-ink-500">{portal.sync_note}</p>
                  )}
                  {portal.last_error && (
                    <p className="rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-700">
                      Last error: {portal.last_error}
                    </p>
                  )}
                  <p className="text-xs text-ink-400">
                    {portal.last_sync_at
                      ? `Last synchronization: ${new Date(portal.last_sync_at).toLocaleString()}`
                      : "Never synchronized"}
                    {isLinkedIn ? " · Scopes: openid, profile, email" : ""}
                  </p>
                </CardBody>
              </Card>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
