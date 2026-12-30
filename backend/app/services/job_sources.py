"""External job board adapters (free sources, no API keys).

Each adapter normalizes a third-party payload into a common dict shape.
Search is partial-failure tolerant: one dead source never sinks the
whole request — its error lands in `errors` alongside everyone's results.
"""

import re
from datetime import datetime, timezone
from html import unescape

import httpx

SOURCES = ("remotive", "arbeitnow", "remoteok", "adzuna")

_TIMEOUT = 15.0
_USER_AGENT = "Skillgraph/1.0 (career-agent academic project)"


def adzuna_configured() -> bool:
    """True when Adzuna credentials are present (Phase 4.6)."""
    from app.config import settings

    return bool(settings.ADZUNA_APP_ID and settings.ADZUNA_APP_KEY)


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    without_tags = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", unescape(without_tags)).strip()


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _parse_unix(value) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(int(value), tz=timezone.utc)
    except (TypeError, ValueError, OSError):
        return None


def _parse_salary(value) -> float | None:
    """Coerce an API salary field to a positive float, else None."""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num > 0 else None


async def search_external(
    keywords: str = "",
    location: str = "",
    sources: list[str] | None = None,
    limit: int = 10,
) -> dict:
    explicitly_requested = bool(sources)
    wanted = [s for s in (sources or list(SOURCES)) if s in SOURCES] or list(SOURCES)
    # Adzuna is opt-in via credentials: silently skipped when part of the
    # default fan-out, but an explicit request without keys gets an error.
    if not adzuna_configured():
        if explicitly_requested and "adzuna" in wanted:
            return {
                "results": [],
                "errors": {"adzuna": "not configured (set ADZUNA_APP_ID and ADZUNA_APP_KEY)"},
            }
        wanted = [s for s in wanted if s != "adzuna"]
    limit = max(1, min(int(limit or 10), 25))

    adapters = {
        "remotive": _search_remotive,
        "arbeitnow": _search_arbeitnow,
        "remoteok": _search_remoteok,
        "adzuna": _search_adzuna,
    }

    results: list[dict] = []
    errors: dict[str, str] = {}
    async with httpx.AsyncClient(
        timeout=_TIMEOUT, headers={"User-Agent": _USER_AGENT}
    ) as client:
        for source in wanted:
            try:
                items = await adapters[source](client, keywords, location, limit)
                results.extend(items[:limit])
            except Exception as exc:  # noqa: BLE001 — partial failure is the contract
                errors[source] = str(exc)[:200]
    return {"results": results, "errors": errors}


async def _search_remotive(
    client: httpx.AsyncClient, keywords: str, location: str, limit: int
) -> list[dict]:
    params: dict = {"limit": limit}
    if keywords.strip():
        params["search"] = keywords.strip()
    resp = await client.get("https://remotive.com/api/remote-jobs", params=params)
    resp.raise_for_status()
    jobs = resp.json().get("jobs") or []

    loc = location.strip().lower()
    out = []
    for j in jobs:
        if not isinstance(j, dict):
            continue
        job_location = strip_html(j.get("candidate_required_location")) or "Remote"
        if loc and loc not in job_location.lower():
            continue
        title = strip_html(j.get("title"))
        if not title:
            continue
        out.append(
            {
                "source": "remotive",
                "external_id": str(j.get("id")),
                "title": title,
                "company": strip_html(j.get("company_name")) or None,
                "location": job_location,
                "description": strip_html(j.get("description"))[:4000] or None,
                "url": j.get("url"),
                "posted_at": _parse_iso(j.get("publication_date")),
                "salary_min": _parse_salary(j.get("salary_min")),
                "salary_max": _parse_salary(j.get("salary_max")),
                "salary_currency": str(j.get("salary_currency") or "")[:8] or None,
            }
        )
    return out


async def _search_arbeitnow(
    client: httpx.AsyncClient, keywords: str, location: str, limit: int
) -> list[dict]:
    resp = await client.get("https://www.arbeitnow.com/api/job-board-api")
    resp.raise_for_status()
    jobs = resp.json().get("data") or []

    kw = keywords.strip().lower()
    loc = location.strip().lower()
    out = []
    for j in jobs:
        if not isinstance(j, dict):
            continue
        title = strip_html(j.get("title"))
        description = strip_html(j.get("description"))
        tags = " ".join(str(t) for t in (j.get("tags") or []))
        if kw and kw not in f"{title} {description} {tags}".lower():
            continue
        job_location = strip_html(j.get("location")) or (
            "Remote" if j.get("remote") else ""
        )
        if loc and loc not in job_location.lower() and not j.get("remote"):
            continue
        if not title:
            continue
        slug = str(j.get("slug") or "")
        out.append(
            {
                "source": "arbeitnow",
                "external_id": slug,
                "title": title,
                "company": strip_html(j.get("company_name")) or None,
                "location": job_location or None,
                "description": description[:4000] or None,
                "url": f"https://www.arbeitnow.com/job/{slug}" if slug else None,
                "posted_at": _parse_unix(j.get("posted_at")),
                # Arbeitnow's API exposes no salary fields.
                "salary_min": None,
                "salary_max": None,
                "salary_currency": None,
            }
        )
        if len(out) >= limit:
            break
    return out


async def _search_adzuna(
    client: httpx.AsyncClient,
    keywords: str,
    location: str,
    limit: int,
    *,
    page: int = 1,
) -> list[dict]:
    """Premium source (Phase 4.6). Only reached when credentials are set."""
    from app.config import settings

    params: dict = {
        "app_id": settings.ADZUNA_APP_ID,
        "app_key": settings.ADZUNA_APP_KEY,
        "results_per_page": min(limit, 25),
        "content-type": "application/json",
    }
    if keywords.strip():
        params["what"] = keywords.strip()
    if location.strip():
        params["where"] = location.strip()

    resp = await client.get(
        f"https://api.adzuna.com/v1/api/jobs/{settings.ADZUNA_COUNTRY}/search/{max(1, int(page))}",
        params=params,
    )
    resp.raise_for_status()
    jobs = resp.json().get("results") or []

    out = []
    for j in jobs:
        if not isinstance(j, dict) or j.get("id") in (None, ""):
            continue
        title = strip_html(j.get("title"))
        if not title:
            continue
        company = strip_html((j.get("company") or {}).get("display_name"))
        loc = strip_html((j.get("location") or {}).get("display_name")) or None
        out.append(
            {
                "source": "adzuna",
                "external_id": str(j["id"]),
                "title": title,
                "company": company or None,
                "location": loc,
                "description": strip_html(j.get("description"))[:4000] or None,
                "url": j.get("redirect_url"),
                "posted_at": _parse_iso(j.get("created")),
                "salary_min": _parse_salary(j.get("salary_min")),
                "salary_max": _parse_salary(j.get("salary_max")),
                "salary_currency": None,  # Adzuna returns localized amounts
            }
        )
        if len(out) >= limit:
            break
    return out


async def _search_remoteok(
    client: httpx.AsyncClient, keywords: str, location: str, limit: int
) -> list[dict]:
    resp = await client.get("https://remoteok.com/api")
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list):
        return []

    kw = keywords.strip().lower()
    loc = location.strip().lower()
    out = []
    for j in data:
        # First element is a legal notice dict without a real job id.
        if not isinstance(j, dict) or j.get("id") in (None, ""):
            continue
        title = strip_html(j.get("position"))
        description = strip_html(j.get("description"))
        tags = " ".join(str(t) for t in (j.get("tags") or []))
        if kw and kw not in f"{title} {description} {tags}".lower():
            continue
        job_location = strip_html(j.get("location")) or "Remote"
        if loc and loc not in job_location.lower():
            continue
        if not title:
            continue
        out.append(
            {
                "source": "remoteok",
                "external_id": str(j.get("id")),
                "title": title,
                "company": strip_html(j.get("company")) or None,
                "location": job_location,
                "description": description[:4000] or None,
                "url": j.get("url"),
                "posted_at": _parse_iso(j.get("date")),
                # RemoteOK documents salary in USD; no currency field.
                "salary_min": _parse_salary(j.get("salary_min")),
                "salary_max": _parse_salary(j.get("salary_max")),
                "salary_currency": "USD" if (j.get("salary_min") or j.get("salary_max")) else None,
            }
        )
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------
# Phase 2: unified adapter interface.
#
# The legacy module-level functions (`search_external` + `_search_*`) above are
# kept untouched for backward compatibility. The classes below wrap those
# public API calls with a common interface used by daily discovery:
#   fetch_jobs(preferences) -> normalized job dicts
#   normalize_job(raw_job)  -> normalized record (validated)
#   health_check()          -> lightweight reachability/configuration report
# Sources that have no legitimate free access method are documented in
# SOURCE_INFO and route through the manual / email / bulk import pipeline.
# ---------------------------------------------------------------------------

import asyncio  # noqa: E402

from app.services.normalization import JobValidationError, normalize_job_record  # noqa: E402


class SourceNotConfiguredError(RuntimeError):
    """Raised when a source requires credentials that are not configured."""


class UnknownSourceError(ValueError):
    """Raised for an unknown source name."""


class SourceFetchError(RuntimeError):
    def __init__(self, message: str, *, rate_limited: bool = False, transient: bool = False):
        super().__init__(message)
        self.rate_limited = rate_limited
        self.transient = transient


def _error_status_code(exc: Exception) -> int | None:
    """Best-effort HTTP status extraction (works with stub responses too)."""
    response = getattr(exc, "response", None)
    code = getattr(response, "status_code", None)
    if isinstance(code, int):
        return code
    match = re.search(r"\b(4\d{2}|5\d{2})\b", str(exc))
    return int(match.group(1)) if match else None


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, (SourceNotConfiguredError, SourceFetchError)):
        return False
    if isinstance(exc, (httpx.RequestError, httpx.TimeoutException)):
        return True
    code = _error_status_code(exc)
    if code is not None:
        return code == 429 or code >= 500
    return False


def _is_rate_limited(exc: Exception) -> bool:
    code = _error_status_code(exc)
    return code == 429


def _keyword_queries(preferences: dict | None) -> list[str]:
    """Queries to run against a source.

    Explicit `keywords` wins; otherwise up to 3 preferred titles are searched
    individually (a source like Remotive matches a single free-text query, so
    searching only the first preferred title would hide the rest).
    """
    prefs = preferences or {}
    if prefs.get("keywords"):
        return [str(prefs["keywords"]).strip()]
    titles = prefs.get("preferred_titles") or prefs.get("titles") or []
    if isinstance(titles, str):
        titles = [titles]
    queries = [str(t).strip() for t in titles if str(t).strip()]
    return queries[:3] or [""]


def _location_from_preferences(preferences: dict | None) -> str:
    """Only use an *explicit* single location filter from preferences.

    Discovery intentionally does not pass the user's general location list to
    the source APIs: Remotive/RemoteOK filter server-side by substring and
    would drop worldwide-remote roles. Location compatibility is evaluated
    later by the deterministic eligibility/scoring engine instead.
    """
    prefs = preferences or {}
    loc = prefs.get("location")
    return str(loc).strip() if loc else ""


class JobSourceAdapter:
    """Consistent adapter interface for every job provider (Phase 2.3)."""

    name: str = ""
    label: str = ""
    kind: str = "api"  # api | premium_api | manual | email | unsupported
    description: str = ""
    homepage: str = ""
    docs_url: str = ""
    requires_credentials: bool = False
    supports_auto_fetch: bool = True
    limitations: str = ""

    def credentials_configured(self) -> bool:
        return True

    def normalize_job(self, raw_job: dict) -> dict:
        """Normalize + validate a raw job dict; raises JobValidationError."""
        record = normalize_job_record({**raw_job, "source": raw_job.get("source") or self.name})
        if len(record.get("title") or "") < 2:
            raise JobValidationError("title is too short")
        return record

    async def fetch_jobs(self, preferences: dict | None = None, *, limit: int | None = None) -> list[dict]:
        raise NotImplementedError

    async def health_check(self) -> dict:
        """Cheap reachability/config check used by the source-management UI."""
        configured = self.credentials_configured()
        return {
            "source": self.name,
            "configured": configured,
            "ok": configured,
            "message": "configured" if configured else "missing credentials",
        }

    def info(self) -> dict:
        configured = self.credentials_configured()
        return {
            "name": self.name,
            "label": self.label or self.name.title(),
            "kind": self.kind,
            "description": self.description,
            "homepage": self.homepage,
            "docs_url": self.docs_url,
            "requires_credentials": self.requires_credentials,
            "configured": configured,
            "available": bool(configured and self.supports_auto_fetch),
            "supports_auto_fetch": self.supports_auto_fetch,
            "limitations": self.limitations,
        }


class _LegacyApiAdapter(JobSourceAdapter):
    """Adapter backed by one of the existing `_search_*` functions."""

    searcher = None  # set on subclasses
    max_limit: int = 25
    paginated: bool = False

    async def _collect(self, client, keywords: str, location: str, limit: int) -> list[dict]:
        if self.paginated:
            results: list[dict] = []
            page = 1
            while len(results) < limit and page <= 4:
                batch = await self.searcher(client, keywords, location, limit - len(results), page=page)
                results.extend(batch)
                if len(batch) < min(limit, 25):
                    break
                page += 1
            return results[:limit]
        return await self.searcher(client, keywords, location, limit)

    async def fetch_jobs(self, preferences: dict | None = None, *, limit: int | None = None) -> list[dict]:
        if not self.credentials_configured():
            raise SourceNotConfiguredError(
                f"{self.name} is not configured (set ADZUNA_APP_ID and ADZUNA_APP_KEY)"
            )
        prefs = preferences or {}
        limit = int(limit if limit is not None else prefs.get("limit") or 25)
        limit = max(1, min(limit, self.max_limit))
        queries = _keyword_queries(prefs)
        location = _location_from_preferences(prefs)
        per_query = max(1, (limit + len(queries) - 1) // len(queries))
        collected: list[dict] = []
        seen_ids: set[str] = set()
        async with httpx.AsyncClient(
            timeout=_TIMEOUT, headers={"User-Agent": _USER_AGENT}
        ) as client:
            for query in queries:
                batch = await self._collect(client, query, location, per_query)
                for item in batch:
                    ext_id = str(item.get("external_id") or "")
                    if ext_id in seen_ids:
                        continue
                    seen_ids.add(ext_id)
                    collected.append(item)
                    if len(collected) >= limit:
                        break
                if len(collected) >= limit:
                    break
        return collected[:limit]

    async def health_check(self) -> dict:
        configured = self.credentials_configured()
        if not configured:
            return {
                "source": self.name,
                "configured": False,
                "ok": False,
                "message": "missing credentials (set ADZUNA_APP_ID and ADZUNA_APP_KEY)",
            }
        # A real network probe is deliberately avoided here: health checks
        # must be cheap and never trigger rate limits. Source-run history
        # provides the actual last-success/failure telemetry.
        return {
            "source": self.name,
            "configured": True,
            "ok": True,
            "message": "configured (reachability tracked by source runs)",
        }


class RemotiveAdapter(_LegacyApiAdapter):
    name = "remotive"
    label = "Remotive"
    kind = "api"
    searcher = staticmethod(_search_remotive)
    max_limit = 100
    description = "Free public API for remote jobs (Remotive)."
    homepage = "https://remotive.com"
    docs_url = "https://remotive.com/api/remote-jobs"
    limitations = "Remote-only listings. Public API asks for attribution/backlink; no scraping used."


class ArbeitnowAdapter(_LegacyApiAdapter):
    name = "arbeitnow"
    label = "Arbeitnow"
    kind = "api"
    searcher = staticmethod(_search_arbeitnow)
    description = "Free public job-board API (Arbeitnow)."
    homepage = "https://www.arbeitnow.com"
    docs_url = "https://www.arbeitnow.com/jobs"
    limitations = "Single public feed page (no pagination); Europe-heavy listings; no salary data."


class RemoteOKAdapter(_LegacyApiAdapter):
    name = "remoteok"
    label = "RemoteOK"
    kind = "api"
    searcher = staticmethod(_search_remoteok)
    max_limit = 100
    description = "Free public remote-jobs API (RemoteOK)."
    homepage = "https://remoteok.com"
    docs_url = "https://remoteok.com/api"
    limitations = "Remote-only listings; API requests attribution/backlink; salary documented in USD."


class AdzunaAdapter(_LegacyApiAdapter):
    name = "adzuna"
    label = "Adzuna"
    kind = "premium_api"
    searcher = staticmethod(_search_adzuna)
    max_limit = 100
    paginated = True
    requires_credentials = True
    description = "Official Adzuna job-search API (free tier with app id/key)."
    homepage = "https://www.adzuna.com"
    docs_url = "https://developer.adzuna.com"
    limitations = "Requires ADZUNA_APP_ID and ADZUNA_APP_KEY; skipped automatically when unset."

    def credentials_configured(self) -> bool:
        return adzuna_configured()


class ManualImportAdapter(JobSourceAdapter):
    """Manual URL / job-description import — no automated fetching."""

    name = "manual"
    label = "Manual import"
    kind = "manual"
    supports_auto_fetch = False
    description = "Paste a job URL or job description; enters the same normalization/dedup pipeline."
    limitations = "Requires the user to provide the listing details."


class EmailImportAdapter(JobSourceAdapter):
    """User-provided job-alert emails / exported listings — no mailbox login."""

    name = "email"
    label = "Job-alert email import"
    kind = "email"
    supports_auto_fetch = False
    description = "Paste or upload job-alert email text/EML; alerts are parsed locally and imported."
    limitations = (
        "No Gmail/mailbox OAuth login or scraping. Users forward/paste job-alert emails "
        "or export them."
    )


# Non-fetchable platforms: documented explicitly instead of fake connectors.
UNSUPPORTED_PLATFORMS: dict[str, dict] = {
    "linkedin": {
        "label": "LinkedIn",
        "status": "unsupported",
        "reason": (
            "No free public job-search API. Official partner/enterprise APIs require "
            "approval and licensing; scraping or anti-bot bypass is not implemented."
        ),
        "alternative": "Copy the job URL/description into Manual import, or paste LinkedIn job-alert emails via Email import.",
        "homepage": "https://www.linkedin.com/jobs",
    },
    "naukri": {
        "label": "Naukri",
        "status": "unsupported",
        "reason": (
            "No public API for job listings; paid/partner access only and the site "
            "blocks automated scraping."
        ),
        "alternative": "Use Manual import or upload Naukri job-alert emails (Email import).",
        "homepage": "https://www.naukri.com",
    },
    "indeed": {
        "label": "Indeed",
        "status": "unsupported",
        "reason": (
            "Indeed's Publisher/Job Sync APIs are partner-gated and not freely available; "
            "scraping is prohibited by their terms."
        ),
        "alternative": "Import Indeed job links manually or paste Indeed job-alert emails via Email import.",
        "homepage": "https://www.indeed.com",
    },
    "foundit": {
        "label": "Foundit (Monster India)",
        "status": "unsupported",
        "reason": "No public job-listing API; automated access is restricted.",
        "alternative": "Use Manual import or upload exported/pasted Foundit job alerts.",
        "homepage": "https://www.foundit.in",
    },
    "wellfound": {
        "label": "Wellfound (AngelList Talent)",
        "status": "unsupported",
        "reason": "No public API for job listings; scraping is against their terms.",
        "alternative": "Use Manual import for individual roles or paste Wellfound alert emails.",
        "homepage": "https://wellfound.com",
    },
    "cutshort": {
        "label": "Cutshort",
        "status": "unsupported",
        "reason": "No public job-listing API available for third-party integrations.",
        "alternative": "Use Manual import or upload Cutshort job-alert emails.",
        "homepage": "https://cutshort.io",
    },
}

SOURCE_INFO: dict[str, dict] = {
    **UNSUPPORTED_PLATFORMS,
    "remotive": {
        "label": "Remotive",
        "status": "supported",
        "reason": "Free public API (https://remotive.com/api/remote-jobs).",
        "alternative": None,
        "homepage": "https://remotive.com",
    },
    "arbeitnow": {
        "label": "Arbeitnow",
        "status": "supported",
        "reason": "Free public job-board API.",
        "alternative": None,
        "homepage": "https://www.arbeitnow.com",
    },
    "remoteok": {
        "label": "RemoteOK",
        "status": "supported",
        "reason": "Free public API with attribution.",
        "alternative": None,
        "homepage": "https://remoteok.com",
    },
    "adzuna": {
        "label": "Adzuna",
        "status": "needs_configuration",
        "reason": "Official API requiring ADZUNA_APP_ID and ADZUNA_APP_KEY.",
        "alternative": "Set Adzuna credentials in the backend environment to enable it.",
        "homepage": "https://developer.adzuna.com",
    },
    "manual": {
        "label": "Manual import",
        "status": "supported",
        "reason": "User-pasted job URL or description.",
        "alternative": None,
    },
    "email": {
        "label": "Job-alert email import",
        "status": "supported",
        "reason": "User-pasted/uploaded job-alert email text.",
        "alternative": None,
    },
}

ADAPTERS: dict[str, JobSourceAdapter] = {
    "remotive": RemotiveAdapter(),
    "arbeitnow": ArbeitnowAdapter(),
    "remoteok": RemoteOKAdapter(),
    "adzuna": AdzunaAdapter(),
    "manual": ManualImportAdapter(),
    "email": EmailImportAdapter(),
}


def get_adapter(source: str) -> JobSourceAdapter:
    adapter = ADAPTERS.get(str(source or "").strip().lower())
    if adapter is None:
        raise UnknownSourceError(f"Unknown job source: {source}")
    return adapter


def all_adapters() -> list[JobSourceAdapter]:
    return list(ADAPTERS.values())


def fetchable_source_names() -> list[str]:
    return [a.name for a in ADAPTERS.values() if a.supports_auto_fetch]


def source_catalog() -> list[dict]:
    """Metadata for the source-management UI (never includes credentials)."""
    catalog: list[dict] = []
    for adapter in ADAPTERS.values():
        if adapter.name == "manual":
            continue
        info = adapter.info()
        info["status"] = SOURCE_INFO.get(adapter.name, {}).get("status") or (
            "available" if info["available"] else "needs_configuration"
        )
        info["reason"] = SOURCE_INFO.get(adapter.name, {}).get("reason", adapter.description)
        info["alternative"] = SOURCE_INFO.get(adapter.name, {}).get("alternative")
        catalog.append(info)
    for key, info in UNSUPPORTED_PLATFORMS.items():
        catalog.append({
            "name": key,
            "label": info["label"],
            "kind": "unsupported",
            "description": info["reason"],
            "homepage": info["homepage"],
            "docs_url": None,
            "requires_credentials": False,
            "configured": False,
            "available": False,
            "supports_auto_fetch": False,
            "limitations": info["reason"],
            "status": info["status"],
            "reason": info["reason"],
            "alternative": info["alternative"],
        })
    return catalog


async def fetch_source_jobs(
    source: str,
    preferences: dict | None = None,
    *,
    limit: int | None = None,
    retries: int | None = None,
    backoff_seconds: float | None = None,
    sleep=asyncio.sleep,
) -> dict:
    """Fetch + normalize + validate jobs from one source with retry/backoff.

    Never raises for provider failures: returns
    {"source", "jobs", "error", "rejected", "rate_limited", "attempts"}.
    Provider failures are isolated so callers can continue with other sources.
    """
    from app.config import settings

    prefs = preferences or {}
    max_retries = settings.SOURCE_MAX_RETRIES if retries is None else retries
    backoff = (
        settings.SOURCE_RETRY_BACKOFF_SECONDS if backoff_seconds is None else backoff_seconds
    )
    try:
        adapter = get_adapter(source)
    except UnknownSourceError as exc:
        return {
            "source": source, "jobs": [], "error": str(exc), "rejected": 0,
            "rate_limited": False, "attempts": 0,
        }
    if not adapter.supports_auto_fetch:
        return {
            "source": adapter.name, "jobs": [],
            "error": f"{adapter.name} is an import channel, not a fetchable source",
            "rejected": 0, "rate_limited": False, "attempts": 0,
        }
    if not adapter.credentials_configured():
        return {
            "source": adapter.name, "jobs": [],
            "error": "not configured (set ADZUNA_APP_ID and ADZUNA_APP_KEY)",
            "rejected": 0, "rate_limited": False, "attempts": 0,
        }

    attempts = 0
    rate_limited = False
    last_error = "unknown error"
    raw_jobs: list[dict] | None = None

    for attempt in range(max_retries + 1):
        attempts += 1
        try:
            raw_jobs = await adapter.fetch_jobs(prefs, limit=limit)
            last_error = ""
            break
        except SourceNotConfiguredError as exc:
            last_error = str(exc)
            break
        except Exception as exc:  # noqa: BLE001 — provider isolation contract
            last_error = str(exc)[:300] or exc.__class__.__name__
            rate_limited = rate_limited or _is_rate_limited(exc)
            retryable = _is_retryable(exc)
            if _is_rate_limited(exc):
                # 429: respect the provider's rate limit before retrying.
                rate_limited = True
                retryable = attempt < max_retries
                if retryable:
                    await sleep(max(backoff, settings.SOURCE_RATE_LIMIT_DELAY_SECONDS) * (attempt + 1))
                    continue
            if retryable and attempt < max_retries:
                await sleep(backoff * (2 ** attempt))
                continue
            break

    if raw_jobs is None:
        return {
            "source": adapter.name,
            "jobs": [],
            "error": last_error or "source fetch failed",
            "rejected": 0,
            "rate_limited": rate_limited,
            "attempts": attempts,
        }

    normalized: list[dict] = []
    rejected = 0
    for raw in raw_jobs:
        try:
            if not isinstance(raw, dict):
                raise JobValidationError("job record must be an object")
            normalized.append(adapter.normalize_job(raw))
        except JobValidationError:
            rejected += 1
        except Exception:  # noqa: BLE001 — one malformed record never sinks the batch
            rejected += 1
    return {
        "source": adapter.name,
        "jobs": normalized,
        "error": None,
        "rejected": rejected,
        "rate_limited": rate_limited,
        "attempts": attempts,
    }
