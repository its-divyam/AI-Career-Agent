"""Connected job portals: OAuth framework + honest capability registry
(aggregation Phases 2 / 13).

Hard rules enforced here:
  * official OAuth 2.0 only — authorization-URL generation, signed state
    (CSRF), code exchange, refresh, revocation;
  * portal passwords are never requested, stored, or transmitted;
  * session cookies are never collected or reused;
  * no CAPTCHA/MFA/anti-bot bypass, no scraping, ever;
  * a connection ≠ job-data access. The registry declares exactly which
    data operations each provider permits, and connection status reflects
    reality (``connected_no_job_access`` when authentication works but job
    retrieval is not granted by the provider's program).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.portal import JobSourceConnection
from app.services.token_crypto import decrypt_token, encrypt_token, new_oauth_state_nonce

logger = logging.getLogger("skillgraph.portals")

STATE_TTL_SECONDS = 600


class PortalNotConfiguredError(RuntimeError):
    """Provider OAuth credentials are absent (client id/secret)."""


class PortalStateError(ValueError):
    """State validation failed (CSRF, expiry, provider mismatch)."""


class PortalOAuthError(RuntimeError):
    """Token exchange/refresh failed at the provider."""


@dataclass(frozen=True)
class PortalProvider:
    """Declarative registry entry for one portal.

    ``supports_job_retrieval`` is the honesty switch: True only when the
    provider's approved API program actually grants job-search/saved-job
    data for standard authorized accounts.
    """

    name: str
    label: str
    homepage: str
    docs_url: str | None
    authorization_url: str | None
    token_url: str | None
    revoke_url: str | None
    scopes: list[str]
    supports_job_retrieval: bool
    supports_saved_jobs_sync: bool
    supports_applications_sync: bool
    approval_requirement: str
    data_notes: str


PROVIDERS: dict[str, PortalProvider] = {
    "linkedin": PortalProvider(
        name="linkedin",
        label="LinkedIn",
        homepage="https://www.linkedin.com",
        docs_url="https://learn.microsoft.com/en-us/linkedin/shared/authentication/authentication",
        authorization_url="https://www.linkedin.com/oauth/v2/authorization",
        token_url="https://www.linkedin.com/oauth/v2/accessToken",
        revoke_url="https://www.linkedin.com/oauth/v2/revoke",
        scopes=["openid", "profile", "email"],
        # Member authentication grants identity only. Job-search and
        # saved-jobs data are Talent-Solutions partner programs.
        supports_job_retrieval=False,
        supports_saved_jobs_sync=False,
        supports_applications_sync=False,
        approval_requirement=(
            "Job data access requires an approved Talent Solutions partner "
            "agreement. Standard member OAuth grants identity (openid/profile) only."
        ),
        data_notes=(
            "Only the profile fields the member consents to are stored. No job "
            "listings are synchronized because no such permission exists for "
            "standard OAuth members."
        ),
    ),
    "indeed": PortalProvider(
        name="indeed",
        label="Indeed",
        homepage="https://www.indeed.com",
        docs_url="https://developers.indeed.com",
        authorization_url=None,  # no candidate-side OAuth program available
        token_url=None,
        revoke_url=None,
        scopes=[],
        supports_job_retrieval=False,
        supports_saved_jobs_sync=False,
        supports_applications_sync=False,
        approval_requirement=(
            "Job-feed access is partner-gated (publisher / job sync APIs). "
            "Employer-side OAuth does not provide a candidate job feed."
        ),
        data_notes="No connection is created until a partner program is available.",
    ),
    "naukri": PortalProvider(
        name="naukri",
        label="Naukri",
        homepage="https://www.naukri.com",
        docs_url=None,
        authorization_url=None,
        token_url=None,
        revoke_url=None,
        scopes=[],
        supports_job_retrieval=False,
        supports_saved_jobs_sync=False,
        supports_applications_sync=False,
        approval_requirement=(
            "Naukri has no public candidate-side API; listing access is a paid "
            "partnership. Employer ATS APIs do not provide candidate search."
        ),
        data_notes="No connection is created until a partner program is available.",
    ),
}


def get_provider(provider: str) -> PortalProvider:
    p = PROVIDERS.get((provider or "").strip().lower())
    if p is None:
        raise KeyError(f"unknown portal provider: {provider}")
    return p


def provider_catalog() -> list[dict]:
    """Honest, capability-first catalog for the Connected Portals UI."""
    out: list[dict] = []
    for p in PROVIDERS.values():
        oauth_ready = bool(p.authorization_url and p.token_url)
        credentials_ready = oauth_ready and bool(
            getattr(settings, f"{p.name.upper()}_CLIENT_ID", "")
            and getattr(settings, f"{p.name.upper()}_CLIENT_SECRET", "")
        )
        out.append({
            "provider": p.name,
            "label": p.label,
            "homepage": p.homepage,
            "docs_url": p.docs_url,
            "connectable": oauth_ready,
            "credentials_configured": credentials_ready,
            "requested_scopes": p.scopes,
            "capabilities": {
                "authenticate": oauth_ready,
                "job_retrieval": p.supports_job_retrieval,
                "saved_jobs_sync": p.supports_saved_jobs_sync,
                "applications_sync": p.supports_applications_sync,
                "revoke": bool(p.revoke_url),
            },
            "approval_requirement": p.approval_requirement,
            "data_notes": p.data_notes,
            "alternatives": [
                "Manual job import (paste a URL or description)",
                "Job-alert email import",
            ],
        })
    return out


# ---------------------------------------------------------------------------
# Signed OAuth state (CSRF protection)
# ---------------------------------------------------------------------------


def _state_secret() -> bytes:
    return settings.JWT_SECRET_KEY.encode("utf-8")


def _state_signature(payload_b64: str) -> str:
    return hmac.new(_state_secret(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()


def build_authorization_url(
    provider: PortalProvider,
    user_id: str,
    redirect_uri: str,
) -> tuple[str, str]:
    """Return (authorization_url, state). State is HMAC-signed and expires."""
    if not (provider.authorization_url and provider.token_url):
        raise PortalNotConfiguredError(f"{provider.name} has no OAuth program available")
    client_id = getattr(settings, f"{provider.name.upper()}_CLIENT_ID", "")
    if not client_id:
        raise PortalNotConfiguredError(
            f"{provider.name.upper()}_CLIENT_ID is not configured"
        )
    payload = json.dumps({
        "u": user_id,
        "p": provider.name,
        "t": int(time.time()),
        "n": new_oauth_state_nonce(),
    }, separators=(",", ":"))
    payload_b64 = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii").rstrip("=")
    state = f"{payload_b64}.{_state_signature(payload_b64)}"

    from urllib.parse import urlencode

    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": " ".join(provider.scopes),
    }
    sep = "&" if "?" in provider.authorization_url else "?"
    return f"{provider.authorization_url}{sep}{urlencode(params)}", state


def validate_state(state: str, provider: PortalProvider) -> str:
    """Verify signature, provider match and TTL; returns the user_id."""
    if not state or "." not in state:
        raise PortalStateError("invalid state")
    payload_b64, signature = state.rsplit(".", 1)
    if not hmac.compare_digest(_state_signature(payload_b64), signature):
        raise PortalStateError("state signature mismatch")
    padded = payload_b64 + "=" * (-len(payload_b64) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, UnicodeDecodeError) as exc:
        raise PortalStateError("state payload malformed") from exc
    if payload.get("p") != provider.name:
        raise PortalStateError("state provider mismatch")
    issued = int(payload.get("t") or 0)
    if issued <= 0 or time.time() - issued > STATE_TTL_SECONDS:
        raise PortalStateError("state expired")
    user_id = str(payload.get("u") or "")
    if not user_id:
        raise PortalStateError("state user missing")
    return user_id


# ---------------------------------------------------------------------------
# Token exchange / refresh / revoke
# ---------------------------------------------------------------------------


async def exchange_code(
    provider: PortalProvider, code: str, redirect_uri: str
) -> dict:
    """Exchange an authorization code for tokens. Raises PortalOAuthError."""
    client_id = getattr(settings, f"{provider.name.upper()}_CLIENT_ID", "")
    client_secret = getattr(settings, f"{provider.name.upper()}_CLIENT_SECRET", "")
    if not (client_id and client_secret and provider.token_url):
        raise PortalNotConfiguredError(
            f"{provider.name} OAuth credentials are not configured"
        )
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(
                provider.token_url,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "client_id": client_id,
                    "client_secret": client_secret,
                },
                headers={"Accept": "application/json"},
            )
    except httpx.RequestError as exc:
        raise PortalOAuthError(f"token endpoint unreachable ({type(exc).__name__})") from exc
    if resp.status_code != 200:
        # Never include the response body (could echo the code) in the error.
        raise PortalOAuthError(f"token exchange failed with status {resp.status_code}")
    data = resp.json()
    if not isinstance(data, dict) or not data.get("access_token"):
        raise PortalOAuthError("token response missing access_token")
    return data


async def refresh_access_token(provider: PortalProvider, refresh_token: str) -> dict:
    client_id = getattr(settings, f"{provider.name.upper()}_CLIENT_ID", "")
    client_secret = getattr(settings, f"{provider.name.upper()}_CLIENT_SECRET", "")
    if not (client_id and client_secret and provider.token_url):
        raise PortalNotConfiguredError(f"{provider.name} OAuth credentials are not configured")
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(
                provider.token_url,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                    "client_id": client_id,
                    "client_secret": client_secret,
                },
                headers={"Accept": "application/json"},
            )
    except httpx.RequestError as exc:
        raise PortalOAuthError(f"token endpoint unreachable ({type(exc).__name__})") from exc
    if resp.status_code != 200:
        raise PortalOAuthError(f"token refresh failed with status {resp.status_code}")
    data = resp.json()
    if not isinstance(data, dict) or not data.get("access_token"):
        raise PortalOAuthError("refresh response missing access_token")
    return data


async def revoke_token(provider: PortalProvider, access_token: str) -> bool:
    """Best-effort revocation at the provider; never raises."""
    if not provider.revoke_url:
        return False
    client_id = getattr(settings, f"{provider.name.upper()}_CLIENT_ID", "")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                provider.revoke_url,
                data={"token": access_token, "client_id": client_id},
            )
        return resp.status_code == 200
    except Exception:  # noqa: BLE001 — revocation is best-effort
        return False


# ---------------------------------------------------------------------------
# Connection persistence
# ---------------------------------------------------------------------------


def _connection_status_for(provider: PortalProvider) -> str:
    """Honest status: a successful member OAuth does NOT imply job access."""
    return "connected" if provider.supports_job_retrieval else "connected_no_job_access"


async def get_connection(db: AsyncSession, user_id: str, provider: str) -> JobSourceConnection | None:
    return (await db.execute(
        select(JobSourceConnection).where(
            JobSourceConnection.user_id == user_id,
            JobSourceConnection.provider == provider,
        )
    )).scalar_one_or_none()


def connection_to_dict(conn: JobSourceConnection | None, provider: PortalProvider) -> dict:
    base = {
        "provider": provider.name,
        "label": provider.label,
        "capabilities": {
            "authenticate": bool(provider.authorization_url and provider.token_url),
            "job_retrieval": provider.supports_job_retrieval,
            "saved_jobs_sync": provider.supports_saved_jobs_sync,
            "applications_sync": provider.supports_applications_sync,
        },
        "approval_requirement": provider.approval_requirement,
    }
    if conn is None:
        return {**base, "status": "not_connected", "connected": False}
    return {
        **base,
        "status": conn.status,
        "connected": conn.status in ("connected", "connected_no_job_access"),
        "scopes": (conn.granted_scopes or {}).get("items", []),
        "external_account_label": conn.external_account_label,
        "token_expires_at": conn.token_expires_at.isoformat() if conn.token_expires_at else None,
        "last_sync_at": conn.last_sync_at.isoformat() if conn.last_sync_at else None,
        "sync_note": conn.sync_note,
        "last_error": conn.last_error,
    }


async def upsert_tokens(
    db: AsyncSession,
    *,
    user_id: str,
    provider: PortalProvider,
    token_payload: dict,
    granted_scopes: list[str] | None = None,
) -> JobSourceConnection:
    """Store encrypted tokens + honest status. Never logs token material."""
    expires_in = token_payload.get("expires_in")
    expires_at = None
    if isinstance(expires_in, (int, float)) and expires_in > 0:
        from datetime import datetime, timedelta, timezone

        expires_at = datetime.now(timezone.utc) + timedelta(seconds=float(expires_in))
    scope_value = token_payload.get("scope")
    if granted_scopes is None:
        granted_scopes = (
            [s for s in str(scope_value or "").replace(",", " ").split() if s]
            or list(provider.scopes)
        )
    conn = await get_connection(db, user_id, provider.name)
    if conn is None:
        conn = JobSourceConnection(user_id=user_id, provider=provider.name)
        db.add(conn)
    conn.status = _connection_status_for(provider)
    conn.access_token_encrypted = encrypt_token(str(token_payload["access_token"]))
    refresh = token_payload.get("refresh_token")
    if refresh:
        conn.refresh_token_encrypted = encrypt_token(str(refresh))
    conn.token_expires_at = expires_at
    conn.scopes = {"requested": list(provider.scopes)}
    conn.granted_scopes = {"items": granted_scopes}
    conn.authorized_capabilities = {
        "job_retrieval": provider.supports_job_retrieval,
        "saved_jobs_sync": provider.supports_saved_jobs_sync,
        "applications_sync": provider.supports_applications_sync,
    }
    conn.sync_note = (
        "Connected for identity only — this provider does not grant job data "
        "to standard authorized accounts." if not provider.supports_job_retrieval else None
    )
    conn.last_error = None
    return conn
