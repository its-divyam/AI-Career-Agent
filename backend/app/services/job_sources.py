"""External job board adapters (free sources, no API keys).

Each adapter normalizes a third-party payload into a common dict shape.
Search is partial-failure tolerant: one dead source never sinks the
whole request — its error lands in `errors` alongside everyone's results.
"""

import re
from datetime import datetime, timezone
from html import unescape

import httpx

SOURCES = ("remotive", "arbeitnow", "remoteok")

_TIMEOUT = 15.0
_USER_AGENT = "Skillgraph/1.0 (career-agent academic project)"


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


async def search_external(
    keywords: str = "",
    location: str = "",
    sources: list[str] | None = None,
    limit: int = 10,
) -> dict:
    wanted = [s for s in (sources or list(SOURCES)) if s in SOURCES] or list(SOURCES)
    limit = max(1, min(int(limit or 10), 25))

    adapters = {
        "remotive": _search_remotive,
        "arbeitnow": _search_arbeitnow,
        "remoteok": _search_remoteok,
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
            }
        )
        if len(out) >= limit:
            break
    return out
