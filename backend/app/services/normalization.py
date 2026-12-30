"""Job normalization, validation, safe-URL handling and dedup helpers (Phase 1/2).

Pure deterministic functions shared by adapters, manual/bulk/email import and
the daily discovery pipeline. No network or DB access here.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from html import unescape
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

EMPLOYMENT_TYPES = ("full_time", "internship", "part_time", "contract", "unknown")
WORK_MODES = ("remote", "hybrid", "onsite", "unknown")

_TRACKING_PARAMS = {
    "gh_src", "ref", "referrer", "source", "src", "trk", "trackingid",
    "mc_cid", "mc_eid", "fbclid", "gclid", "igshid", "lever-source",
    "lever-origin", "ashby_jid_source",
}

_LEGAL_SUFFIXES = {
    "inc", "incorporated", "ltd", "limited", "llc", "llp", "plc", "pvt",
    "private", "corp", "corporation", "co", "company", "gmbh", "srl", "sa",
    "bv", "ag", "pte",
}

_STOPWORDS = {
    "the", "and", "for", "with", "you", "your", "our", "are", "will", "that",
    "this", "from", "have", "has", "they", "their", "who", "what", "into",
    "not", "but", "all", "can", "any", "may", "more", "other", "than", "then",
    "them", "these", "those", "such", "also", "about", "over", "under", "job",
    "role", "work", "working", "team", "teams", "company", "candidate",
    "candidates", "experience", "years", "year", "skills", "skill", "using",
    "use", "used", "including", "etc", "per", "via", "within", "across",
    "both", "each", "own", "new", "well", "must", "should", "would", "could",
}

_DOMAIN_RULES: list[tuple[str, list[str]]] = [
    ("LLM Application Development", [
        "llm", "large language model", "langchain", "llamaindex", "llama index",
        "rag", "retrieval augmented", "prompt engineering", "ai agent",
        "ai agents", "chatbot", "conversational ai",
    ]),
    ("Generative AI", [
        "generative ai", "genai", "gen ai", "diffusion model", "stable diffusion",
        "text to image", "text-to-image",
    ]),
    ("AI Automation", [
        "ai automation", "workflow automation", "automation engineer", "n8n",
        "zapier", "make.com", "rpa", "robotic process automation",
    ]),
    ("Data Science", [
        "data science", "data scientist", "predictive modeling", "forecasting",
        "statistical modeling",
    ]),
    ("Data Analytics", [
        "data analyst", "data analytics", "business intelligence", "power bi",
        "tableau", "looker", "analytics engineer", "bi analyst",
    ]),
    ("Machine Learning", [
        "machine learning", "ml engineer", "deep learning", "pytorch",
        "tensorflow", "computer vision", "nlp", "natural language processing",
        "mlops", "ml scientist", "ai/ml", "ai ml",
    ]),
    ("Python Development", [
        "python developer", "python engineer", "django", "fastapi", "flask",
        "python backend",
    ]),
    ("Artificial Intelligence", [
        "artificial intelligence", "ai engineer", "ai developer", "ai consultant",
        "ai specialist", "ai intern", "ai research",
    ]),
    ("Web Development", [
        "frontend", "front end", "front-end", "full stack", "fullstack",
        "full-stack", "react", "next.js", "web developer", "javascript developer",
        "ui developer",
    ]),
    ("DevOps & Cloud", [
        "devops", "site reliability", "sre", "kubernetes", "cloud engineer",
        "platform engineer", "infrastructure engineer",
    ]),
    ("Software Development", [
        "software engineer", "software developer", "backend", "back end",
        "back-end", "api developer", "programmer",
    ]),
]


class JobValidationError(ValueError):
    """Raised when a job record cannot be normalised (missing required fields)."""


def clean_text(text: str | None, *, max_len: int | None = None) -> str:
    """Strip HTML tags, unescape entities and collapse whitespace."""
    if not text:
        return ""
    without_tags = re.sub(r"<[^>]+>", " ", str(text))
    cleaned = re.sub(r"\s+", " ", unescape(without_tags)).strip()
    if max_len is not None:
        cleaned = cleaned[:max_len].strip()
    return cleaned


def _clean_multiline(text: str | None, *, max_len: int | None = None) -> str:
    if not text:
        return ""
    raw = str(text).replace("\r\n", "\n").replace("\r", "\n")
    if "<" in raw and ">" in raw:
        raw = re.sub(r"<br\s*/?>", "\n", raw, flags=re.IGNORECASE)
        raw = re.sub(r"</(p|li|div|h[1-6])>", "\n", raw, flags=re.IGNORECASE)
        raw = re.sub(r"<li[^>]*>", "- ", raw, flags=re.IGNORECASE)
        raw = re.sub(r"<[^>]+>", " ", raw)
        raw = unescape(raw)
    raw = re.sub(r"[ \t]+", " ", raw)
    raw = re.sub(r"\n\s*\n+", "\n\n", raw).strip()
    if max_len is not None:
        raw = raw[:max_len].strip()
    return raw


def _strip_accents_basic(value: str) -> str:
    return (
        value.replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'")
        .replace("\u2018", "'").replace("\u00a0", " ")
    )


def normalize_company(company: str | None) -> str:
    if not company:
        return ""
    text = _strip_accents_basic(clean_text(company)).lower()
    text = re.sub(r"[^a-z0-9& ]+", " ", text)
    tokens = [t for t in text.split() if t]
    while tokens and tokens[-1] in _LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def normalize_title(title: str | None) -> str:
    if not title:
        return ""
    text = _strip_accents_basic(clean_text(title)).lower()
    # Drop trailing work-mode annotations such as "(Remote)" / "[Hybrid]".
    text = re.sub(r"[\(\[\{]\s*(remote|hybrid|on-?site|in-?office|wfh)\s*[\)\]\}]", " ", text)
    text = re.sub(r"[^a-z0-9+#. ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_location(location: str | None) -> str:
    if not location:
        return ""
    text = _strip_accents_basic(clean_text(location)).lower()
    text = re.sub(r"[^a-z0-9, ]+", " ", text)
    parts = []
    for part in text.split(","):
        cleaned = " ".join(part.split()).strip()
        if cleaned and cleaned not in {
            "remote", "hybrid", "onsite", "on-site", "on site", "worldwide",
            "anywhere", "global", "work from home", "wfh",
        }:
            parts.append(cleaned)
    return ", ".join(parts).strip()


def compute_dedup_hash(company: str | None, title: str | None, location: str | None) -> str:
    payload = "|".join([
        normalize_company(company),
        normalize_title(title),
        normalize_location(location),
    ])
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def canonicalize_url(url: str | None) -> str | None:
    """Return a safe, canonical http(s) URL or None.

    Rejects non-http(s) schemes (javascript:, data:, file: ...), strips
    fragments and marketing/tracking parameters, lowercases the host."""
    if not url:
        return None
    raw = str(url).strip()
    if not raw or len(raw) > 2048:
        return None
    try:
        parts = urlsplit(raw)
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https"):
        return None
    if not parts.netloc or not parts.hostname:
        return None
    host = parts.hostname.lower()
    if any(c in host for c in (" ", "\n", "\t", "@")):
        return None
    # Drop credentials if present in the URL.
    netloc = host
    if parts.port and not (
        (parts.scheme.lower() == "http" and parts.port == 80)
        or (parts.scheme.lower() == "https" and parts.port == 443)
    ):
        netloc = f"{host}:{parts.port}"
    path = re.sub(r"/{2,}", "/", parts.path or "")
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    kept_params = []
    for key, value in parse_qsl(parts.query, keep_blank_values=False):
        lower = key.lower()
        if lower.startswith("utm_") or lower in _TRACKING_PARAMS:
            continue
        kept_params.append((key, value))
    kept_params.sort()
    query = urlencode(kept_params)
    return urlunsplit((parts.scheme.lower(), netloc, path, query, ""))


def is_safe_public_url(url: str | None) -> bool:
    return canonicalize_url(url) is not None


def description_tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    words = re.findall(r"[a-z0-9+#.]+", clean_text(text).lower())
    return {
        w.strip(".") for w in words
        if len(w.strip(".")) >= 3 and w.strip(".") not in _STOPWORDS
    }


def description_similarity(a: str | None, b: str | None) -> float:
    """Token Jaccard similarity in [0, 1]. Empty inputs score 0."""
    ta, tb = description_tokens(a), description_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _contains_phrase(text: str, phrase: str) -> bool:
    phrase = phrase.lower().strip()
    if not phrase:
        return False
    if len(phrase) <= 3:
        return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None
    return phrase in text


def derive_work_mode(
    title: str | None,
    description: str | None,
    location: str | None,
    remote_flag: bool | None = None,
) -> str:
    title_l = (title or "").lower()
    desc_l = (description or "").lower()
    loc_l = (location or "").lower()
    combined = f"{title_l}\n{loc_l}\n{desc_l}"
    if _contains_phrase(combined, "hybrid"):
        return "hybrid"
    if remote_flag is True:
        return "remote"
    if re.search(r"\b(fully remote|remote[- ]first|work from home|work from anywhere|wfh|telecommute|telecommuting|remote position|remote role|remote job|100% remote)\b", combined):
        return "remote"
    if re.search(r"\bremote\b", title_l) or re.search(r"\b(remote|worldwide|anywhere|global)\b", loc_l):
        return "remote"
    if re.search(r"\b(on-?site|in[- ]office|office[- ]based)\b", combined):
        return "onsite"
    if loc_l.strip():
        return "onsite"
    return "unknown"


def derive_employment_type(
    title: str | None,
    description: str | None,
    explicit: str | None = None,
) -> str:
    if explicit:
        norm = str(explicit).strip().lower().replace("-", "_").replace(" ", "_")
        mapping = {
            "full_time": "full_time", "fulltime": "full_time", "permanent": "full_time",
            "internship": "internship", "intern": "internship", "internship_full_time": "internship",
            "part_time": "part_time", "parttime": "part_time",
            "contract": "contract", "contractor": "contract", "freelance": "contract",
            "temporary": "contract", "unknown": "unknown",
        }
        if norm in mapping:
            return mapping[norm]
    title_l = (title or "").lower()
    desc_l = (description or "").lower()
    if re.search(r"\b(intern|internship|interns)\b", title_l):
        return "internship"
    if re.search(r"\b(internship|intern)\b", desc_l) and re.search(r"\b(intern|internship)\b", f"{title_l} {desc_l[:400]}"):
        if re.search(r"\b(internship|interns?)\b", title_l):
            return "internship"
    if re.search(r"\bpart[- ]time\b", title_l) or re.search(r"\bpart[- ]time\b", desc_l[:600]):
        return "part_time"
    if re.search(r"\b(contract|contractor|freelance)\b", title_l) or re.search(r"\b(contract role|contract position|fixed[- ]term contract)\b", desc_l[:600]):
        return "contract"
    if re.search(r"\bfull[- ]time\b", title_l) or re.search(r"\bfull[- ]time\b", desc_l[:600]):
        return "full_time"
    if re.search(r"\b(internship)\b", desc_l[:500]):
        return "internship"
    return "unknown"


def derive_domain(title: str | None, description: str | None) -> str:
    title_l = (title or "").lower()
    combined = f"{title_l}\n{(description or '').lower()[:2500]}"
    for domain, keywords in _DOMAIN_RULES:
        for kw in keywords:
            if _contains_phrase(title_l, kw):
                return domain
    for domain, keywords in _DOMAIN_RULES:
        for kw in keywords:
            if _contains_phrase(combined, kw):
                return domain
    return "Other"


def derive_experience_level(
    title: str | None,
    description: str | None,
    years_min: float | None = None,
) -> str:
    title_l = (title or "").lower()
    desc_l = (description or "").lower()[:1500]
    if re.search(r"\b(intern|internship)\b", title_l):
        return "internship"
    if re.search(r"\b(principal|staff engineer|head of|director|vp |vice president|chief)\b", title_l):
        return "lead"
    if re.search(r"\b(senior|sr\.?|lead)\b", title_l):
        return "senior"
    if re.search(r"\b(fresher|freshers|entry[- ]level|graduate|trainee|junior|jr\.?)\b", title_l):
        return "entry"
    if years_min is not None:
        if years_min <= 0:
            return "fresher"
        if years_min <= 2:
            return "entry"
        if years_min <= 4:
            return "mid"
        return "senior"
    if re.search(r"\b(fresher|freshers|entry[- ]level|no prior experience|recent graduate|0[- ]?1 years?|0[- ]?2 years?)\b", desc_l):
        return "fresher"
    if re.search(r"\b(mid[- ]level|2[- ]?5 years?|3[- ]?5 years?)\b", desc_l):
        return "mid"
    if re.search(r"\b(senior|5\+? years?|7\+? years?|8\+? years?|10\+? years?)\b", desc_l):
        return "senior"
    return "unknown"


def _parse_dt(value) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(int(value), tz=timezone.utc)
        except (TypeError, ValueError, OSError):
            return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _to_float(value) -> float | None:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if num > 0 else None


def normalize_job_record(raw: dict) -> dict:
    """Normalize a raw listing (from any adapter/import) into the common shape.

    Raises JobValidationError when required fields are missing. Never invents
    posting dates or salary data.
    """
    if not isinstance(raw, dict):
        raise JobValidationError("job record must be an object")
    source = str(raw.get("source") or "").strip().lower()[:32]
    external_id = str(raw.get("external_id") or "").strip()
    title = clean_text(raw.get("title"), max_len=300)
    if not source:
        raise JobValidationError("missing source")
    if not external_id:
        raise JobValidationError("missing external_id")
    if not title:
        raise JobValidationError("missing title")

    company = clean_text(raw.get("company"), max_len=200) or None
    location = clean_text(raw.get("location"), max_len=200) or None
    description = _clean_multiline(
        raw.get("description") if raw.get("description") is not None else raw.get("raw_description"),
        max_len=8000,
    ) or None
    raw_url = raw.get("url")
    canonical_url = canonicalize_url(raw_url)
    url = canonical_url

    posted_at = _parse_dt(raw.get("posted_at"))
    expires_at = _parse_dt(raw.get("expires_at"))
    salary_min = _to_float(raw.get("salary_min"))
    salary_max = _to_float(raw.get("salary_max"))
    if salary_min is not None and salary_max is not None and salary_max < salary_min:
        salary_min, salary_max = salary_max, salary_min
    salary_currency = str(raw.get("salary_currency") or "").strip().upper()[:8] or None

    remote_flag = raw.get("remote")
    work_mode = raw.get("work_mode")
    if work_mode not in WORK_MODES:
        work_mode = derive_work_mode(title, description, location, remote_flag if isinstance(remote_flag, bool) else None)
    employment_type = derive_employment_type(title, description, raw.get("employment_type"))
    domain = raw.get("domain") if isinstance(raw.get("domain"), str) and raw.get("domain") else derive_domain(title, description)
    experience_level = raw.get("experience_level") if isinstance(raw.get("experience_level"), str) and raw.get("experience_level") else derive_experience_level(title, description)

    return {
        "source": source,
        "external_id": external_id[:200],
        "title": title,
        "company": company,
        "location": location,
        "raw_description": description,
        "url": url,
        "canonical_url": canonical_url,
        "posted_at": posted_at,
        "expires_at": expires_at,
        "salary_min": salary_min,
        "salary_max": salary_max,
        "salary_currency": salary_currency,
        "work_mode": work_mode,
        "employment_type": employment_type,
        "domain": domain,
        "experience_level": experience_level,
        "normalized_company": normalize_company(company) or None,
        "normalized_title": normalize_title(title) or None,
        "normalized_location": normalize_location(location) or None,
        "dedup_hash": compute_dedup_hash(company, title, location),
    }
