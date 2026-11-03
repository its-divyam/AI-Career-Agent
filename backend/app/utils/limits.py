"""Shared slowapi limiter (import-safe from routers and app factory).

Keying: prefer the authenticated user (JWT `sub`) so limits follow the
account, not the network — IP-only keys let one user behind a NAT burn
another's quota and let an attacker rotate IPs to dodge limits. Falls
back to the client address for anonymous traffic.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings
from app.utils.auth import decode_access_token


def rate_limit_key(request) -> str:
    """Per-user key when a valid Bearer token is present, else per-IP."""
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        user_id = decode_access_token(auth[7:].strip())
        if user_id:
            return f"user:{user_id}"
    return f"ip:{get_remote_address(request)}"


limiter = Limiter(
    key_func=rate_limit_key,
    default_limits=[settings.RATE_LIMIT_DEFAULT],
)
# Env-controlled so tests/CI can disable without code changes.
limiter.enabled = settings.RATE_LIMIT_ENABLED
