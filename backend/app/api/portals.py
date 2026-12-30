"""Connected Job Portals API (aggregation Phase 2).

Connection statuses are always honest:
  * ``connected`` — OAuth succeeded AND the provider's program grants the
    capability the user expects;
  * ``connected_no_job_access`` — OAuth succeeded but the provider does not
    grant job data to standard authorized accounts (e.g. LinkedIn member
    auth = identity only);
  * ``pending_authorization`` — the provider requires a partnership;
  * ``not_connected`` / ``disconnected`` / ``error``.

Tokens are encrypted at rest and never returned by any endpoint here.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.portal import JobSourceConnection
from app.models.user import User
from app.services.portal_connections import (
    PortalNotConfiguredError,
    PortalOAuthError,
    PortalStateError,
    PROVIDERS,
    build_authorization_url,
    connection_to_dict,
    exchange_code,
    get_connection,
    get_provider,
    provider_catalog,
    refresh_access_token,
    revoke_token,
    upsert_tokens,
    validate_state,
)
from app.services.token_crypto import decrypt_token
from app.utils.dependencies import get_current_user
from app.utils.limits import limiter

logger = logging.getLogger("skillgraph.portals_api")

router = APIRouter(prefix="/portals", tags=["portals"])


class CallbackResponse(BaseModel):
    provider: str
    status: str
    connected: bool


@router.get("")
async def list_portals(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Portal catalog + the user's honest connection statuses."""
    catalog = provider_catalog()
    connections = []
    for entry in catalog:
        provider = get_provider(entry["provider"])
        conn = await get_connection(db, user.id, provider.name)
        connections.append(connection_to_dict(conn, provider))
    return {"portals": connections, "catalog": catalog}


@router.post("/{provider}/connect")
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def connect_portal(
    request: Request,
    provider: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Begin the official OAuth flow, or report pending authorization."""
    try:
        p = get_provider(provider)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown portal provider")
    if p.name not in ("linkedin",):
        # No candidate-side OAuth program: the adapter interface exists, the
        # provider approval does not. Never pretend otherwise.
        return {
            "provider": p.name,
            "status": "pending_authorization",
            "connected": False,
            "reason": p.approval_requirement,
            "alternatives": ["Manual job import", "Job-alert email import"],
        }
    try:
        url, state = build_authorization_url(p, user.id, settings.LINKEDIN_REDIRECT_URI)
    except PortalNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {
        "provider": p.name,
        "authorization_url": url,
        "state": state,
        "status": "authorization_required",
    }


@router.get("/{provider}/callback")
async def oauth_callback(
    provider: str,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    """OAuth redirect target. State carries the user (signed, TTL-bound)."""
    try:
        p = get_provider(provider)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown portal provider")
    if error:
        raise HTTPException(status_code=400, detail=f"Authorization failed: {error}")
    if not code or not state:
        raise HTTPException(status_code=400, detail="Missing code or state")
    try:
        user_id = validate_state(state, p)
    except PortalStateError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    try:
        tokens = await exchange_code(p, code, settings.LINKEDIN_REDIRECT_URI)
    except PortalNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except PortalOAuthError as exc:
        logger.warning("OAuth exchange failed for %s: %s", p.name, exc)
        raise HTTPException(status_code=502, detail="Token exchange with the provider failed")
    conn = await upsert_tokens(db, user_id=user_id, provider=p, token_payload=tokens)
    await db.flush()
    return CallbackResponse(provider=p.name, status=conn.status, connected=True).model_dump()


@router.post("/{provider}/disconnect")
async def disconnect_portal(
    provider: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        p = get_provider(provider)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown portal provider")
    conn = await get_connection(db, user.id, p.name)
    if conn is None:
        raise HTTPException(status_code=404, detail="No connection for this provider")
    access = decrypt_token(conn.access_token_encrypted)
    if access:
        await revoke_token(p, access)  # best-effort; local state cleared regardless
    conn.status = "disconnected"
    conn.access_token_encrypted = None
    conn.refresh_token_encrypted = None
    conn.token_expires_at = None
    conn.last_error = None
    conn.updated_at = datetime.now(timezone.utc)
    await db.flush()
    return {"provider": p.name, "status": "disconnected", "connected": False}


@router.post("/{provider}/refresh")
@limiter.limit(settings.RATE_LIMIT_AUTH)
async def refresh_portal(
    request: Request,
    provider: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        p = get_provider(provider)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown portal provider")
    conn = await get_connection(db, user.id, p.name)
    if conn is None or not conn.refresh_token_encrypted:
        raise HTTPException(status_code=404, detail="No refreshable connection for this provider")
    refresh = decrypt_token(conn.refresh_token_encrypted)
    if not refresh:
        conn.status = "error"
        conn.last_error = "Stored refresh token could not be decrypted — reconnect required"
        raise HTTPException(status_code=409, detail=conn.last_error)
    try:
        tokens = await refresh_access_token(p, refresh)
    except PortalNotConfiguredError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except PortalOAuthError as exc:
        conn.status = "error"
        conn.last_error = str(exc)
        await db.flush()
        raise HTTPException(status_code=502, detail="Token refresh with the provider failed")
    conn = await upsert_tokens(
        db, user_id=user.id, provider=p, token_payload=tokens,
        granted_scopes=(conn.granted_scopes or {}).get("items"),
    )
    await db.flush()
    return {"provider": p.name, "status": conn.status, "connected": True}


@router.get("/{provider}/status")
async def portal_status(
    provider: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        p = get_provider(provider)
    except KeyError:
        raise HTTPException(status_code=404, detail="Unknown portal provider")
    conn = await get_connection(db, user.id, p.name)
    return connection_to_dict(conn, p)
