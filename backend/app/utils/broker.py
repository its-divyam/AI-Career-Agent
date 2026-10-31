"""Broker reachability pre-flight shared by task-enqueueing routers."""

from urllib.parse import urlparse

from app.config import settings


def broker_reachable(timeout: float = 2.0) -> bool:
    """Fast TCP pre-flight so a dead broker means instant sync fallback."""
    import socket

    parts = urlparse(settings.REDIS_URL)
    if parts.scheme not in ("redis", "rediss"):
        return True
    try:
        with socket.create_connection(
            (parts.hostname or "localhost", parts.port or 6379), timeout=timeout
        ):
            return True
    except OSError:
        return False
