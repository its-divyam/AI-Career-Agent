"""Shared test setup: disable rate limiting before the app is imported."""

import os

os.environ.setdefault("RATE_LIMIT_ENABLED", "false")
