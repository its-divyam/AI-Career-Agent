"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { api } from "@/lib/api";
import { isLoggedIn } from "@/lib/auth";
import { Badge } from "@/components/ui/Badge";
import { Card, CardBody, CardHeader } from "@/components/ui/Card";
import { Icon } from "@/components/ui/Icon";
import { PageHeader } from "@/components/ui/PageHeader";

/** OAuth redirect landing: exchanges the authorization code via the signed
 *  state (the backend endpoint is unauthenticated by design — the state
 *  carries and verifies the user). */
export default function PortalCallbackPage() {
  const params = useParams<{ provider: string }>();
  const provider = (params?.provider ?? "").toString();
  const [status, setStatus] = useState<"working" | "connected" | "error">("working");
  const [detail, setDetail] = useState("");

  useEffect(() => {
    if (!provider) return;
    const url = new URL(window.location.href);
    const code = url.searchParams.get("code");
    const state = url.searchParams.get("state");
    const error = url.searchParams.get("error");
    if (!isLoggedIn()) {
      setStatus("error");
      setDetail("Please log in first, then retry the connection.");
      return;
    }
    if (error) {
      setStatus("error");
      setDetail(`Authorization was cancelled or refused (${error}).`);
      return;
    }
    if (!code || !state) {
      setStatus("error");
      setDetail("Missing authorization code or state.");
      return;
    }
    void (async () => {
      try {
        const res = await api.portals.callback(provider, code, state);
        setStatus(res.connected ? "connected" : "error");
        setDetail(
          res.status === "connected_no_job_access"
            ? "Connected for identity only — this provider does not grant job data to standard accounts."
            : `Connection status: ${res.status}`
        );
      } catch (err: unknown) {
        setStatus("error");
        setDetail(err instanceof Error ? err.message : "Authorization exchange failed");
      }
    })();
  }, [provider]);

  return (
    <div className="animate-fade-in space-y-6">
      <PageHeader
        title="Portal connection"
        description={`Result of the ${provider || "portal"} authorization flow.`}
      />
      <Card>
        <CardHeader title={status === "working" ? "Completing authorization…" : "Authorization result"} />
        <CardBody className="space-y-4">
          {status === "working" && (
            <p className="flex items-center gap-2 text-sm text-ink-500">
              <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
              Exchanging the authorization code…
            </p>
          )}
          {status === "connected" && (
            <div className="space-y-3">
              <Badge tone="brand" dot>
                Connected
              </Badge>
              <p className="text-sm text-ink-700">{detail}</p>
            </div>
          )}
          {status === "error" && (
            <div className="space-y-3">
              <Badge tone="danger" dot>
                Not connected
              </Badge>
              <p className="text-sm text-ink-700">{detail}</p>
            </div>
          )}
          <Link
            href="/portals"
            className="inline-flex items-center gap-1.5 text-sm font-medium text-brand-600 hover:underline"
          >
            <Icon name="arrowLeft" size={14} />
            Back to connected portals
          </Link>
        </CardBody>
      </Card>
    </div>
  );
}
