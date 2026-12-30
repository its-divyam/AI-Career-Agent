"""Encrypted at-rest storage for OAuth tokens (aggregation Phase 13).

Tokens are encrypted with Fernet (AES-128-CBC + HMAC). The key is derived
from ``OAUTH_ENCRYPTION_KEY`` when set, otherwise from the JWT secret with a
domain-separation salt. Deployments outside development must set a dedicated
key (fail-fast mirrors the JWT secret rule).

Secrets are never logged and never returned by any API.
"""

from __future__ import annotations

import base64
import hashlib
import secrets

from cryptography.fernet import Fernet, InvalidToken

_KEY_SALT = b"skillgraph:oauth-token-encryption:v1"


class TokenEncryptionUnavailable(RuntimeError):
    pass


def _fernet() -> Fernet:
    from app.config import settings

    secret = (getattr(settings, "OAUTH_ENCRYPTION_KEY", "") or "").strip()
    if not secret:
        # Domain-separated derivation from the JWT secret keeps local
        # development friction-free while remaining deterministic.
        secret = f"{settings.JWT_SECRET_KEY}:derived-oauth-key"
    if settings.ENV != "development" and not getattr(settings, "OAUTH_ENCRYPTION_KEY", ""):
        raise TokenEncryptionUnavailable(
            "OAUTH_ENCRYPTION_KEY must be set outside development "
            "(python -c \"import secrets; print(secrets.token_urlsafe(32))\")"
        )
    digest = hashlib.sha256(_KEY_SALT + secret.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_token(plaintext: str | None) -> str | None:
    if not plaintext:
        return None
    return _fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str | None) -> str | None:
    if not ciphertext:
        return None
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        # Wrong key / corrupted row: treat as absent, never leak content.
        return None


def new_oauth_state_nonce() -> str:
    return secrets.token_urlsafe(24)
