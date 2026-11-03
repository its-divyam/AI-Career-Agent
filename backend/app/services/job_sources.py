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
    client: httpx.AsyncClient, keywords: str, location: str, limit: int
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
        f"https://api.adzuna.com/v1/api/jobs/{settings.ADZUNA_COUNTRY}/search/1",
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
