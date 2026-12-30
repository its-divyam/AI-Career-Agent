"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api";
import type { NotificationItem, SourceCatalogItem } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { EmptyState } from "@/components/ui/EmptyState";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { formatDate } from "@/lib/format";

function sourceTone(item: SourceCatalogItem): "success" | "warning" | "neutral" | "danger" {
  if (item.kind === "unsupported") return "neutral";
  if (item.configured && item.available) return "success";
  if (item.requires_credentials && !item.configured) return "warning";
  if (item.last_failure_at) return "danger";
  return "neutral";
}

export default function SettingsPage() {
  const router = useRouter();
  const toast = useToast();
  const [sources, setSources] = useState<SourceCatalogItem[]>([]);
  const [enabledSources, setEnabledSources] = useState<string[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busySource, setBusySource] = useState<string | null>(null);
  const [busyNotification, setBusyNotification] = useState<string | null>(null);

  async function loadSources() {
    const data = await api.sources.list();
    setSources(data.sources);
    setEnabledSources(data.enabled_sources);
  }

  async function loadNotifications() {
    const data = await api.notifications.list({ limit: 50 });
    setNotifications(data.notifications);
    setUnreadCount(data.unread_count);
  }

  useEffect(() => {
    if (!isLoggedIn()) {
      router.push("/login");
      return;
    }
    void (async () => {
      try {
        const [sourceData, notificationData] = await Promise.all([
          api.sources.list(),
          api.notifications.list({ limit: 50 }),
        ]);
        setSources(sourceData.sources);
        setEnabledSources(sourceData.enabled_sources);
        setNotifications(notificationData.notifications);
        setUnreadCount(notificationData.unread_count);
      } catch (err: unknown) {
        setError(err instanceof Error ? err.message : "Failed to load settings");
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function toggleSource(item: SourceCatalogItem) {
    setBusySource(item.name);
    setError("");
    try {
      const nextEnabled = !enabledSources.includes(item.name);
      const res = await api.sources.toggle(item.name, nextEnabled);
      setEnabledSources(res.enabled_sources);
      toast.success(`${item.label} ${nextEnabled ? "enabled" : "disabled"}.`);
      await loadSources();
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "Failed to update source";
      setError(msg);
      toast.error(msg);
    } finally {
      setBusySource(null);
    }
  }

  async function markRead(item: NotificationItem) {
    if (item.is_read) return;
    setBusyNotification(item.notification_id);
    try {
      await api.notifications.markRead(item.notification_id);
      await loadNotifications();
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Failed to update notification");
    } finally {
      setBusyNotification(null);
    }
  }

  async function markAllRead() {
    setBusyNotification("all");
    try {
      await api.notifications.markAllRead();
      await loadNotifications();
      toast.success("All notifications marked read.");
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Failed to mark notifications read");
    } finally {
      setBusyNotification(null);
    }
  }

  async function deleteAccount() {
    if (
      typeof window !== "undefined" &&
      !window.confirm(
        "Delete your account and all resumes, applications, matches and reports? This cannot be undone."
      )
    ) {
      return;
    }
    try {
      await api.auth.deleteAccount();
      localStorage.removeItem("token");
      router.push("/login");
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : "Failed to delete account");
    }
  }

  if (loading) {
    return <PageSkeleton label="Loading settings…" />;
  }

  const fetchable = sources.filter((s) => s.supports_auto_fetch);
  const importChannels = sources.filter(
    (s) => !s.supports_auto_fetch && s.kind !== "unsupported"
  );
  const unsupported = sources.filter((s) => s.kind === "unsupported");

  return (
    <div className="animate-fade-in space-y-6">
      <div>
        <h1 className="text-2xl font-bold">Settings</h1>
        <p className="mt-1 text-sm text-gray-500">
          Manage job sources, notifications and account data. Provider
          credentials live only in backend environment variables and are never
          returned to the browser.
        </p>
      </div>

      {error && (
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700">
          {error}
        </div>
      )}

      <Card>
        <CardHeader title="Job sources" />
        <CardBody className="space-y-5">
          <div>
            <h3 className="mb-2 text-sm font-semibold">Automated discovery sources</h3>
            <ul className="space-y-3">
              {fetchable.map((item) => {
                const enabled = enabledSources.includes(item.name);
                return (
                  <li
                    key={item.name}
                    className="flex flex-col gap-3 rounded-lg border border-gray-200 p-3 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-sm font-medium">{item.label}</p>
                        <Badge tone={sourceTone(item)}>{item.status}</Badge>
                        {item.requires_credentials && (
                          <Badge tone={item.configured ? "success" : "warning"}>
                            {item.configured ? "configured" : "needs API keys"}
                          </Badge>
                        )}
                        {item.last_failure_at && (
                          <Badge tone="danger">recent failure</Badge>
                        )}
                      </div>
                      <p className="mt-1 text-xs text-gray-500">{item.description}</p>
                      {item.limitations && (
                        <p className="mt-1 text-xs text-gray-400">{item.limitations}</p>
                      )}
                      {item.last_failure_at && item.last_error && (
                        <p className="mt-1 text-xs text-rose-600">
                          Last error ({formatDate(item.last_failure_at)}): {item.last_error}
                        </p>
                      )}
                      {item.last_run_at && (
                        <p className="mt-1 text-[11px] text-gray-400">
                          Last run {formatDate(item.last_run_at)} · fetched{" "}
                          {item.jobs_fetched_total ?? 0} · stored{" "}
                          {item.jobs_stored_total ?? 0} · errors{" "}
                          {item.error_count ?? 0}
                        </p>
                      )}
                    </div>
                    <div className="flex shrink-0 items-center gap-2">
                      {item.requires_credentials && !item.configured ? (
                        <span className="text-xs text-gray-500">
                          Set credentials in backend env
                        </span>
                      ) : (
                        <Button
                          size="sm"
                          variant={enabled ? "secondary" : "primary"}
                          loading={busySource === item.name}
                          disabled={busySource !== null}
                          onClick={() => void toggleSource(item)}
                        >
                          {enabled ? "Disable" : "Enable"}
                        </Button>
                      )}
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>

          {importChannels.length > 0 && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">Import channels (always available)</h3>
              <ul className="space-y-2">
                {importChannels.map((item) => (
                  <li key={item.name} className="rounded-lg border border-gray-200 p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium">{item.label}</p>
                      <Badge tone="success">available</Badge>
                    </div>
                    <p className="mt-1 text-xs text-gray-500">{item.description}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {unsupported.length > 0 && (
            <div>
              <h3 className="mb-2 text-sm font-semibold">
                Platforms without free public APIs
              </h3>
              <p className="mb-3 text-xs text-gray-500">
                These platforms are documented as unsupported rather than scraped
                or bypassed. Use the listed legitimate import alternative.
              </p>
              <ul className="space-y-2">
                {unsupported.map((item) => (
                  <li key={item.name} className="rounded-lg border border-gray-200 p-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium">{item.label}</p>
                      <Badge tone="neutral">unsupported</Badge>
                    </div>
                    <p className="mt-1 text-xs text-gray-500">{item.reason}</p>
                    {item.alternative && (
                      <p className="mt-1 text-xs text-indigo-700">
                        Alternative: {item.alternative}
                      </p>
                    )}
                    {item.homepage && (
                      <a
                        href={item.homepage}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-1 inline-block text-xs text-indigo-600 hover:underline"
                      >
                        Open official site ↗
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title={`Notifications${unreadCount > 0 ? ` (${unreadCount} unread)` : ""}`}
          action={
            unreadCount > 0 ? (
              <Button
                size="sm"
                variant="secondary"
                loading={busyNotification === "all"}
                onClick={() => void markAllRead()}
              >
                Mark all read
              </Button>
            ) : undefined
          }
        />
        {notifications.length === 0 ? (
          <EmptyState
            icon="🔔"
            title="No notifications yet"
            description="Discovery matches, pending reviews and deadlines will appear here."
          />
        ) : (
          <ul className="divide-y">
            {notifications.map((n) => (
              <li
                key={n.notification_id}
                className={`flex flex-col gap-2 px-5 py-3 sm:flex-row sm:items-start sm:justify-between sm:px-6 ${
                  n.is_read ? "" : "bg-indigo-50/40"
                }`}
              >
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-medium">{n.title}</p>
                    <Badge tone={n.is_read ? "neutral" : "brand"}>
                      {n.is_read ? "read" : "unread"}
                    </Badge>
                    <Badge tone="neutral">{n.kind}</Badge>
                  </div>
                  <p className="mt-1 text-xs text-gray-600">{n.body}</p>
                  <p className="mt-1 text-[11px] text-gray-400">
                    {formatDate(n.created_at)}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  {n.link && (
                    <a
                      href={n.link}
                      className="text-xs font-medium text-indigo-600 hover:underline"
                    >
                      Open
                    </a>
                  )}
                  {!n.is_read && (
                    <Button
                      size="sm"
                      variant="ghost"
                      loading={busyNotification === n.notification_id}
                      onClick={() => void markRead(n)}
                    >
                      Mark read
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card>
        <CardHeader title="Account & privacy" />
        <CardBody className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-gray-600">
            Deleting your account removes your resumes, parsed data, applications,
            matches, reports and vector embeddings.
          </p>
          <Button variant="danger" onClick={() => void deleteAccount()}>
            Delete account
          </Button>
        </CardBody>
      </Card>
    </div>
  );
}
