"""Shared slowapi limiter (import-safe from routers and app factory)."""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.config import settings

limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[settings.RATE_LIMIT_DEFAULT],
)
# Env-controlled so tests/CI can disable without code changes.
limiter.enabled = settings.RATE_LIMIT_ENABLED
