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
import { Icon, type IconName } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";
import { PageSkeleton } from "@/components/ui/Skeleton";
import { useToast } from "@/components/ui/Toast";
import { formatDate } from "@/lib/format";
import clsx from "clsx";

function sourceTone(item: SourceCatalogItem): "success" | "warning" | "neutral" | "danger" {
  if (item.kind === "unsupported") return "neutral";
  if (item.configured && item.available) return "success";
  if (item.requires_credentials && !item.configured) return "warning";
  if (item.last_failure_at) return "danger";
  return "neutral";
}

function sourceIcon(item: SourceCatalogItem): IconName {
  if (item.kind === "unsupported") return "close";
  if (item.supports_auto_fetch) return "radar";
  return "mail";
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
      <PageHeader
        title="Settings"
        description="Manage job sources, notifications and account data. Provider credentials live only in backend environment variables and are never returned to the browser."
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

      <Card>
        <CardHeader
          title="Job sources"
          description="Where daily discovery collects roles from"
        />
        <CardBody className="space-y-6">
          <div>
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink-900">
              <Icon name="radar" size={14} className="text-brand-500" />
              Automated discovery sources
            </h3>
            <ul className="space-y-3">
              {fetchable.map((item) => {
                const enabled = enabledSources.includes(item.name);
                return (
                  <li
                    key={item.name}
                    className={clsx(
                      "flex flex-col gap-3 rounded-xl border p-4 transition-colors sm:flex-row sm:items-center sm:justify-between",
                      enabled ? "border-brand-200 bg-brand-50/30" : "border-ink-200"
                    )}
                  >
                    <div className="flex min-w-0 items-start gap-3">
                      <span
                        aria-hidden="true"
                        className={clsx(
                          "mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg",
                          enabled ? "bg-brand-100 text-brand-700" : "bg-ink-100 text-ink-500"
                        )}
                      >
                        <Icon name={sourceIcon(item)} size={15} />
                      </span>
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="text-sm font-semibold text-ink-900">{item.label}</p>
                          <Badge tone={sourceTone(item)} dot>
                            {item.status}
                          </Badge>
                          {item.requires_credentials && (
                            <Badge tone={item.configured ? "success" : "warning"}>
                              {item.configured ? "configured" : "needs API keys"}
                            </Badge>
                          )}
                          {item.last_failure_at && (
                            <Badge tone="danger">recent failure</Badge>
                          )}
                        </div>
                        <p className="mt-1 text-xs leading-relaxed text-ink-500">{item.description}</p>
                        {item.limitations && (
                          <p className="mt-0.5 text-xs text-ink-400">{item.limitations}</p>
                        )}
                        {item.last_failure_at && item.last_error && (
                          <p className="mt-1 flex items-start gap-1 text-xs text-rose-600">
                            <Icon name="alert" size={11} className="mt-0.5 shrink-0" />
                            Last error ({formatDate(item.last_failure_at)}): {item.last_error}
                          </p>
                        )}
                        {item.last_run_at && (
                          <p className="tnum mt-1 text-[11px] text-ink-400">
                            Last run {formatDate(item.last_run_at)} · fetched{" "}
                            {item.jobs_fetched_total ?? 0} · stored{" "}
                            {item.jobs_stored_total ?? 0} · errors{" "}
                            {item.error_count ?? 0}
                          </p>
                        )}
                      </div>
                    </div>
                    <div className="flex shrink-0 items-center gap-2 sm:pl-12">
                      {item.requires_credentials && !item.configured ? (
                        <span className="text-xs text-ink-500">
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
            <div className="border-t border-ink-100 pt-5">
              <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-ink-900">
                <Icon name="download" size={14} className="text-brand-500" />
                Import channels (always available)
              </h3>
              <ul className="grid gap-3 md:grid-cols-2">
                {importChannels.map((item) => (
                  <li key={item.name} className="rounded-xl border border-ink-200 p-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-semibold text-ink-900">{item.label}</p>
                      <Badge tone="success" dot>
                        available
                      </Badge>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-ink-500">{item.description}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}

          {unsupported.length > 0 && (
            <div className="border-t border-ink-100 pt-5">
              <h3 className="mb-1 flex items-center gap-2 text-sm font-semibold text-ink-900">
                <Icon name="shield" size={14} className="text-ink-400" />
                Platforms without free public APIs
              </h3>
              <p className="mb-3 text-xs leading-relaxed text-ink-500">
                These platforms are documented as unsupported rather than scraped
                or bypassed. Use the listed legitimate import alternative.
              </p>
              <ul className="grid gap-3 md:grid-cols-2">
                {unsupported.map((item) => (
                  <li key={item.name} className="rounded-xl border border-ink-200 bg-ink-50/50 p-4">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-semibold text-ink-900">{item.label}</p>
                      <Badge tone="neutral">unsupported</Badge>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-ink-500">{item.reason}</p>
                    {item.alternative && (
                      <p className="mt-1.5 text-xs font-medium text-brand-700">
                        Alternative: {item.alternative}
                      </p>
                    )}
                    {item.homepage && (
                      <a
                        href={item.homepage}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="mt-1.5 inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:underline"
                      >
                        Open official site
                        <Icon name="external" size={11} />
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
        <div id="notifications" className="scroll-mt-24" />
        <CardHeader
          title={`Notifications${unreadCount > 0 ? ` (${unreadCount} unread)` : ""}`}
          description="Match alerts, review reminders and deadline warnings"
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
            icon="bell"
            title="No notifications yet"
            description="Discovery matches, pending reviews and deadlines will appear here."
          />
        ) : (
          <ul className="divide-y divide-ink-100">
            {notifications.map((n) => (
              <li
                key={n.notification_id}
                className={clsx(
                  "flex flex-col gap-2 px-5 py-3.5 sm:flex-row sm:items-start sm:justify-between sm:px-6",
                  !n.is_read && "bg-brand-50/40"
                )}
              >
                <div className="flex min-w-0 items-start gap-3">
                  <span
                    aria-hidden="true"
                    className={clsx(
                      "mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full",
                      n.is_read ? "bg-ink-100 text-ink-400" : "bg-brand-100 text-brand-600"
                    )}
                  >
                    <Icon name="bell" size={13} />
                  </span>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-sm font-medium text-ink-900">{n.title}</p>
                      <Badge tone={n.is_read ? "neutral" : "brand"}>
                        {n.is_read ? "read" : "unread"}
                      </Badge>
                      <Badge tone="neutral">{n.kind}</Badge>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-ink-600">{n.body}</p>
                    <p className="mt-0.5 text-[11px] text-ink-400">{formatDate(n.created_at)}</p>
                  </div>
                </div>
                <div className="flex shrink-0 items-center gap-2 sm:pl-11">
                  {n.link && (
                    <a
                      href={n.link}
                      className="text-xs font-medium text-brand-600 hover:underline"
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

      <Card className="border-rose-200">
        <CardHeader
          title="Account & privacy"
          description="This action is permanent"
        />
        <CardBody className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="flex items-start gap-2 text-sm leading-relaxed text-ink-600">
            <Icon name="trash" size={15} className="mt-0.5 shrink-0 text-rose-500" />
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
