"""Deterministic job-alert email parser (Phase 2.2 / 5.2).

No mailbox login, OAuth or Gmail integration is required or performed. Users
paste or upload job-alert emails (RFC822/EML or plain text), and the parser
extracts job listings locally. Unsupported/unknown layouts degrade gracefully
to a single listing based on the subject/body rather than inventing data.
"""

from __future__ import annotations

import hashlib
import re
from email import policy
from email.parser import Parser
from html import unescape

from app.services.job_store import external_id_for_manual
from app.services.normalization import canonicalize_url, clean_text

_HEADER_RE = re.compile(
    r"^(from|to|subject|date|content-type|mime-version|reply-to):",
    re.IGNORECASE | re.MULTILINE,
)
_LINK_RE = re.compile(
    r'<a\b[^>]*?href\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_URL_RE = re.compile(r'https?://[^\s<>"\')]+', re.IGNORECASE)
_IGNORE_URL_RE = re.compile(
    r"(unsubscribe|preferences|privacy|terms|twitter\.com|facebook\.com|"
    r"instagram\.com|youtube\.com|play\.google|apps\.apple|mailto:|"
    r"/settings|/account|/help|/login)",
    re.IGNORECASE,
)
_GENERIC_LABELS = {
    "apply", "apply now", "view job", "view role", "see job", "see more",
    "read more", "learn more", "details", "view details", "apply here",
    "click here", "open", "view", "job details", "more info",
}
_TITLE_FIELDS = ("job title", "title", "position", "role")
_COMPANY_FIELDS = ("company", "company name", "employer", "organization", "hiring organization")
_LOCATION_FIELDS = ("location", "job location", "work location", "city")


def _looks_like_email(raw: str) -> bool:
    return bool(_HEADER_RE.search(raw[:2000]))


def _part_text(part) -> str:
    try:
        content = part.get_content()
        if isinstance(content, bytes):
            return content.decode("utf-8", errors="replace")
        if isinstance(content, str):
            return content
    except Exception:  # noqa: BLE001 — malformed MIME parts are tolerated
        pass
    payload = part.get_payload(decode=True)
    if isinstance(payload, bytes):
        return payload.decode("utf-8", errors="replace")
    if isinstance(payload, str):
        return payload
    return ""


def _parse_rfc822(raw: str) -> tuple[str, str, str]:
    msg = Parser(policy=policy.default).parsestr(raw)
    subject = clean_text(str(msg.get("subject") or ""))
    plain_parts: list[str] = []
    html_parts: list[str] = []
    if msg.is_multipart():
        for part in msg.walk():
            if part.is_multipart():
                continue
            disp = str(part.get_content_disposition() or "")
            if disp == "attachment":
                continue
            ctype = part.get_content_type()
            if ctype == "text/plain":
                plain_parts.append(_part_text(part))
            elif ctype == "text/html":
                html_parts.append(_part_text(part))
    else:
        ctype = msg.get_content_type()
        text = _part_text(msg)
        if ctype == "text/html":
            html_parts.append(text)
        else:
            plain_parts.append(text)
    return subject, "\n".join(p for p in plain_parts if p), "\n".join(h for h in html_parts if h)


def _html_to_text(html: str) -> str:
    text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|li|tr|h[1-6]|table|section)>", "\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.replace("\r", "\n").split("\n")]
    return "\n".join(line for line in lines if line)


def _strip_trailing_punct(url: str) -> str:
    return url.rstrip(".,;:)]}>\"'")


def _field_value(lines: list[str], names: tuple[str, ...]) -> str | None:
    for line in lines:
        for name in names:
            match = re.match(
                rf"^\s*(?:[-*•]\s*)?{re.escape(name)}\s*[:\-]\s*(.+?)\s*$",
                line,
                re.IGNORECASE,
            )
            if match:
                value = clean_text(match.group(1))
                if value:
                    return value[:160]
    return None


def _company_from_text(text: str, title: str) -> str | None:
    patterns = [
        r"(?:company|employer|organization)\s*[:\-]\s*([^\n|]{2,80})",
        r"\b([A-Z][A-Za-z0-9&.'\-]*(?:\s+[A-Z][A-Za-z0-9&.'\-]*){0,4})\s+is\s+hiring\b",
        r"\bat\s+([A-Z][A-Za-z0-9&.'\-]*(?:\s+[A-Z][A-Za-z0-9&.'\-]*){0,4})",
    ]
    for pat in patterns:
        match = re.search(pat, f"{title}\n{text}")
        if match:
            value = clean_text(match.group(1)).strip(" .,-|")
            if value and value.lower() not in {"the", "a", "an", "this", "our"}:
                return value[:100]
    return None


def _title_from_url(url: str) -> str | None:
    path = url.split("?", 1)[0].split("#", 1)[0]
    parts = [p for p in path.split("/") if p]
    skip = {
        "job", "jobs", "careers", "career", "apply", "application", "positions",
        "opening", "openings", "view", "details", "remote", "en", "us", "in",
    }
    for segment in reversed(parts):
        seg = segment.lower()
        if seg in skip or re.fullmatch(r"[0-9a-f\-]{6,}", seg) or seg.isdigit():
            continue
        words = [w for w in re.split(r"[-_+%]+", seg) if w and not w.isdigit()]
        if not words:
            continue
        decoded = clean_text(" ".join(words).replace("-", " "))
        if len(decoded) >= 3:
            return " ".join(w.capitalize() if w.islower() else w for w in decoded.split())[:120]
    return None


def _context_for(
    url: str,
    label: str,
    lines: list[str],
    *,
    fallback_text: str,
) -> str:
    idx = None
    for i, line in enumerate(lines):
        if url in line or url.split("://", 1)[-1] in line:
            idx = i
            break
    if idx is None and label:
        for i, line in enumerate(lines):
            if label.lower() in line.lower():
                idx = i
                break
    if idx is None:
        fallback_lines = [l for l in fallback_text.split("\n") if l.strip()]
        return "\n".join(fallback_lines[:12])[:1200]
    window = lines[max(0, idx - 2): min(len(lines), idx + 4)]
    return "\n".join(window)[:1500]


def _single_listing(
    subject: str,
    body: str,
    lines: list[str],
) -> list[dict]:
    body_clean = clean_text(body, max_len=4000)
    if not body_clean and not subject:
        return []
    title = _field_value(lines, _TITLE_FIELDS)
    if not title:
        for field in _COMPANY_FIELDS:
            pass
        first_line = next(
            (clean_text(l) for l in lines if clean_text(l) and len(clean_text(l)) >= 3),
            "",
        )
        if subject and subject.lower() not in {"job alert", "new jobs", "jobs for you"}:
            title = subject
        else:
            title = first_line
    title = (title or "Job alert listing")[:200]
    company = _field_value(lines, _COMPANY_FIELDS) or _company_from_text(body_clean, title)
    location = _field_value(lines, _LOCATION_FIELDS)
    if not location and re.search(r"\bremote\b", f"{title}\n{body_clean[:800]}", re.IGNORECASE):
        location = "Remote"
    digest = hashlib.sha256(
        f"{title}|{company or ''}|{body_clean[:500]}".encode("utf-8")
    ).hexdigest()[:20]
    return [{
        "source": "email",
        "external_id": f"email-{digest}",
        "title": title,
        "company": company,
        "location": location,
        "description": body_clean or None,
        "url": None,
    }]


def parse_email_jobs(raw_email: str, *, max_jobs: int = 25) -> list[dict]:
    """Extract job listing candidates from a pasted/uploaded job-alert email."""
    raw = (raw_email or "").replace("\x00", "").strip()
    if not raw:
        return []
    subject = ""
    plain = ""
    html = ""
    if _looks_like_email(raw):
        try:
            subject, plain, html = _parse_rfc822(raw)
        except Exception:  # noqa: BLE001 — fall back to raw text
            plain = raw
        if not plain and not html:
            plain = raw
    else:
        if re.search(r"<a\b|<html|<body", raw, re.IGNORECASE):
            html = raw
        else:
            plain = raw

    html_text = _html_to_text(html) if html else ""
    body_text = plain.strip() if plain.strip() else html_text
    body_text = body_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in body_text.split("\n")]

    # Ordered link candidates: HTML anchors first (they carry labels), then
    # plain-text URLs.
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    if html:
        for href, label_html in _LINK_RE.findall(html):
            url = canonicalize_url(_strip_trailing_punct(unescape(href.strip())))
            if not url or _IGNORE_URL_RE.search(url):
                continue
            label = clean_text(label_html)
            if url not in seen:
                seen.add(url)
                candidates.append((url, label))
    for match in _URL_RE.finditer(body_text):
        url = canonicalize_url(_strip_trailing_punct(match.group(0)))
        if not url or _IGNORE_URL_RE.search(url):
            continue
        if url not in seen:
            seen.add(url)
            candidates.append((url, ""))

    if not candidates:
        return _single_listing(subject, body_text or raw, lines)

    records: list[dict] = []
    for url, label in candidates[:max_jobs]:
        context = _context_for(url, label, lines, fallback_text=body_text)
        context_clean = clean_text(context, max_len=4000)
        title = None
        if label and label.lower() not in _GENERIC_LABELS and 2 <= len(label) <= 140:
            title = label
        if not title:
            ctx_lines = [l for l in context.split("\n") if l.strip()]
            for line in reversed(ctx_lines):
                candidate = clean_text(line)
                if (
                    2 <= len(candidate) <= 140
                    and candidate.lower() not in _GENERIC_LABELS
                    and not candidate.lower().startswith(("http://", "https://"))
                ):
                    title = candidate
                    break
        if not title:
            title = _title_from_url(url)
        if not title and subject:
            title = subject
        if not title:
            title = "Job listing from email"
        title = clean_text(title, max_len=200)

        company = _field_value(lines[:60], _COMPANY_FIELDS) if len(candidates) == 1 else None
        if not company:
            company = _company_from_text(context_clean, title)
        location = _field_value(lines[:60], _LOCATION_FIELDS) if len(candidates) == 1 else None
        if not location:
            loc_match = re.search(r"Location\s*[:\-]\s*([^\n|]{2,80})", context, re.IGNORECASE)
            if loc_match:
                location = clean_text(loc_match.group(1))[:100]
        if not location and re.search(r"\bremote\b", f"{title}\n{context_clean}", re.IGNORECASE):
            location = "Remote"

        description = clean_text(re.sub(_URL_RE, " ", context_clean), max_len=4000) or None
        records.append({
            "source": "email",
            "external_id": external_id_for_manual(url, title, company),
            "title": title,
            "company": company,
            "location": location,
            "description": description,
            "url": url,
        })
    return records[:max_jobs]
