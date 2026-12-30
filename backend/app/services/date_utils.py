"""Shared date parsing + duration math (resume-intelligence Phase 2).

Extracted from app.services.profile so the resume parser, the candidate
profile builder and the ATS engine all parse employment dates identically.
Pure functions; never invents dates — returns None when input is missing
or ambiguous, and callers flag that to the user.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_MONTH_YEAR_RE = re.compile(r"(?P<month>[A-Za-z]{3,9})\.?\s+(?P<year>\d{4})")
_YEAR_RE = re.compile(r"(?<!\d)(\d{4})(?!\d)")
_NUM_MONTH_YEAR_RE = re.compile(r"\b(?P<m>\d{1,2})[/\-](?P<y>\d{4})\b")
_YEAR_MONTH_NUM_RE = re.compile(r"\b(?P<y>\d{4})[/\-](?P<m>\d{1,2})\b")
_PRESENT_RE = re.compile(r"\b(present|current|now|ongoing|today)\b", re.IGNORECASE)
_RANGE_SPLIT_RE = re.compile(
    r"\s+(?:to|until|through|thru)\s+|\s*[–—]\s*|\s+-\s+|\s*-\s*|\s+–\s*", re.IGNORECASE
)


def parse_month_year(token: str) -> tuple[int | None, int | None]:
    """Parse 'Jan 2023', '2023', '01/2023', '2023-01' etc -> (year, month)."""
    if not token:
        return None, None
    t = str(token).strip().lower().replace(",", " ")
    year: int | None = None
    month: int | None = None

    m = _MONTH_YEAR_RE.search(t)
    if m and m.group("month").lower() in MONTHS:
        month = MONTHS[m.group("month").lower()]
        year = int(m.group("year"))
    else:
        m = _NUM_MONTH_YEAR_RE.search(t)
        if m and 1 <= int(m.group("m")) <= 12:
            month = int(m.group("m"))
            year = int(m.group("y"))
        else:
            m = _YEAR_MONTH_NUM_RE.search(t)
            if m and 1 <= int(m.group("m")) <= 12:
                year = int(m.group("y"))
                month = int(m.group("m"))
    if year is None:
        m = _YEAR_RE.search(t)
        if m:
            year = int(m.group(1))
            # bare years like 2023 are fine; 12345-style noise rejected by regex
    if year is not None and not (1900 <= year <= 2100):
        return None, None
    return year, month


def is_present_token(token: str) -> bool:
    return bool(token) and bool(_PRESENT_RE.search(str(token)))


def parse_date_range(text: str, now: date | None = None) -> tuple[date, date] | None:
    """Parse a dated range string like 'Jan 2020 - Mar 2022' or '2020 to Present'.

    Returns (start, end) with month granularity (day=1 / 28), or None when
    either bound is missing/unparseable. 'Present' resolves to `now`.
    """
    now = now or datetime.now(timezone.utc).date()
    if not text:
        return None
    raw = str(text)
    parts = [p for p in _RANGE_SPLIT_RE.split(raw, maxsplit=1) if p and p.strip()]
    if len(parts) < 2:
        m = re.search(r"(\d{4})\s*[-–—]\s*(\d{4}|present|current|now)", raw, re.I)
        if m:
            parts = [m.group(1), m.group(2)]
    if len(parts) < 2:
        return None
    start_token, end_token = parts[0].strip(), parts[1].strip()
    sy, sm = parse_month_year(start_token)
    if sy is None:
        return None
    if is_present_token(end_token):
        ey, em = now.year, now.month
    else:
        ey, em = parse_month_year(end_token)
        if ey is None:
            return None
    start = date(sy, sm or 1, 1)
    end = date(ey, em or 12, 28)
    if end < start:
        return None
    return start, end


def months_between(start: date, end: date) -> float:
    return max(0.0, (end.year - start.year) * 12 + (end.month - start.month) + 1)


def merge_month_ranges(ranges: list[tuple[date, date]]) -> list[list[date]]:
    """Merge overlapping [start, end] month ranges (overlapping employment)."""
    ordered = sorted(ranges)
    merged: list[list[date]] = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            if end > merged[-1][1]:
                merged[-1][1] = end
        else:
            merged.append([start, end])
    return merged


def total_experience_months(entries: list[dict], now: date | None = None) -> float | None:
    """Total months of dated experience across entries, overlaps merged.

    None when no entry carries a parseable date range.
    """
    now = now or datetime.now(timezone.utc).date()
    ranges: list[tuple[date, date]] = []
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        rng = entry_date_range(entry, now)
        if rng:
            ranges.append(rng)
    if not ranges:
        return None
    total = 0.0
    for start, end in merge_month_ranges(ranges):
        total += months_between(start, end)
    return total


def entry_date_range(entry: dict, now: date | None = None) -> tuple[date, date] | None:
    """Best-effort date range from one parsed experience/education entry."""
    now = now or datetime.now(timezone.utc).date()
    candidates = [
        entry.get("dates"), entry.get("duration"), entry.get("period"),
        entry.get("date_range"), entry.get("date"),
    ]
    start_token = entry.get("start_date") or entry.get("start") or entry.get("from")
    end_token = entry.get("end_date") or entry.get("end") or entry.get("to")
    if not (start_token and end_token):
        for field in candidates:
            text = str(field or "").strip()
            if not text:
                continue
            rng = parse_date_range(text, now)
            if rng:
                return rng
            parts = [p for p in _RANGE_SPLIT_RE.split(text, maxsplit=1) if p and p.strip()]
            if len(parts) == 2:
                start_token, end_token = parts[0], parts[1]
                break
    if not (start_token and end_token):
        return None
    sy, sm = parse_month_year(str(start_token))
    if sy is None:
        return None
    end_text = str(end_token)
    if is_present_token(end_text):
        ey, em = now.year, now.month
    else:
        ey, em = parse_month_year(end_text)
        if ey is None:
            return None
    start = date(sy, sm or 1, 1)
    end = date(ey, em or 12, 28)
    if end < start:
        return None
    return start, end
