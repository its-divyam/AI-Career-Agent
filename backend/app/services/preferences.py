"""User job-discovery preference defaults & helpers (Phase 1)."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.job import UserJobPreference
from app.models.resume import Resume
from app.models.user import User

DEFAULT_DOMAINS = [
    "Artificial Intelligence",
    "Machine Learning",
    "Generative AI",
    "Data Analytics",
    "Data Science",
    "Python Development",
    "AI Automation",
    "LLM Application Development",
]
DEFAULT_LOCATIONS = ["India", "Remote"]
DEFAULT_WORK_MODES = ["remote", "hybrid", "onsite"]
DEFAULT_EMPLOYMENT_TYPES = ["full_time", "internship"]
DEFAULT_EXPERIENCE_LEVELS = ["fresher", "entry"]
DEFAULT_SOURCES = ["remotive", "arbeitnow", "remoteok", "adzuna"]

# Fields that hold JSON lists and must always be serialised as lists.
LIST_FIELDS = (
    "preferred_titles",
    "domains",
    "skills",
    "locations",
    "work_modes",
    "employment_types",
    "experience_levels",
    "excluded_companies",
    "excluded_keywords",
    "enabled_sources",
)

# Boolean notification / automation switches.
BOOL_FIELDS = (
    "prioritize_recent",
    "notify_excellent_matches",
    "notify_strong_matches",
    "notify_pending_reviews",
    "notify_deadlines",
    "notify_source_failures",
    "auto_discovery_enabled",
)

# Personal facts used for eligibility / application answers.
PERSONAL_FIELDS = (
    "candidate_location",
    "work_authorization",
    "requires_sponsorship",
    "willing_to_relocate",
    "availability",
    "salary_expectation",
)


def default_preferences() -> dict:
    return {
        "preferred_titles": [],
        "domains": list(DEFAULT_DOMAINS),
        "skills": [],
        "locations": list(DEFAULT_LOCATIONS),
        "work_modes": list(DEFAULT_WORK_MODES),
        "employment_types": list(DEFAULT_EMPLOYMENT_TYPES),
        "experience_levels": list(DEFAULT_EXPERIENCE_LEVELS),
        "salary_min": None,
        "salary_max": None,
        "salary_currency": "INR",
        "excluded_companies": [],
        "excluded_keywords": [],
        "enabled_sources": list(DEFAULT_SOURCES),
        "freshness_days": 30,
        "prioritize_recent": True,
        "candidate_location": None,
        "work_authorization": None,
        "requires_sponsorship": None,
        "willing_to_relocate": None,
        "availability": None,
        "salary_expectation": None,
        "notify_excellent_matches": True,
        "notify_strong_matches": True,
        "notify_pending_reviews": True,
        "notify_deadlines": True,
        "notify_source_failures": True,
        "auto_discovery_enabled": True,
    }


def serialize_preferences(pref: UserJobPreference) -> dict:
    """Everything the frontend/API needs (no secrets stored here anyway)."""
    out = {"preference_id": str(pref.id)}
    defaults = default_preferences()
    for field in LIST_FIELDS:
        value = getattr(pref, field)
        out[field] = list(value) if isinstance(value, list) else list(defaults[field])
    for field in BOOL_FIELDS:
        value = getattr(pref, field)
        out[field] = defaults[field] if value is None else bool(value)
    out["freshness_days"] = pref.freshness_days if pref.freshness_days is not None else 30
    out["salary_min"] = pref.salary_min
    out["salary_max"] = pref.salary_max
    out["salary_currency"] = pref.salary_currency
    for field in PERSONAL_FIELDS:
        out[field] = getattr(pref, field)
    out["created_at"] = pref.created_at.isoformat() if pref.created_at else None
    out["updated_at"] = pref.updated_at.isoformat() if pref.updated_at else None
    return out


async def get_preferences(session: AsyncSession, user_id: str) -> UserJobPreference | None:
    result = await session.execute(
        select(UserJobPreference).where(UserJobPreference.user_id == user_id)
    )
    return result.scalar_one_or_none()


async def get_or_create_preferences(session: AsyncSession, user_id: str) -> UserJobPreference:
    pref = await get_preferences(session, user_id)
    if pref is not None:
        return pref
    pref = UserJobPreference(user_id=user_id, **default_preferences())
    session.add(pref)
    await session.flush()
    return pref


def apply_preference_patch(pref: UserJobPreference, patch: dict) -> UserJobPreference:
    """Apply validated patch values (caller passes only fields to change)."""
    for field, value in patch.items():
        if field in LIST_FIELDS:
            if value is None:
                value = []
            # De-duplicate while preserving order, strip whitespace, drop blanks.
            cleaned = []
            for item in value:
                text = str(item).strip()
                if text and text not in cleaned:
                    cleaned.append(text)
            setattr(pref, field, cleaned)
        elif field in ("salary_min", "salary_max"):
            setattr(pref, field, value)
        elif field == "freshness_days":
            setattr(pref, field, value)
        else:
            setattr(pref, field, value)
    return pref


def effective_preferences(pref: UserJobPreference | None) -> dict:
    """Dict form with defaults filled — used by discovery/scoring/answers so
    a user without a saved row still gets sensible defaults."""
    defaults = default_preferences()
    if pref is None:
        return defaults
    data = serialize_preferences(pref)
    data.pop("preference_id", None)
    data.pop("created_at", None)
    data.pop("updated_at", None)
    for field in LIST_FIELDS:
        if not isinstance(data.get(field), list):
            data[field] = defaults[field]
    return data


async def active_user_ids(session: AsyncSession, *, require_resume: bool = True) -> list[str]:
    """Active users = those with a parsed resume and discovery not disabled.

    Users without a parsed resume cannot be matched, so they are skipped by
    discovery/report generation instead of failing."""
    active_filter = (
        (UserJobPreference.auto_discovery_enabled.is_(None))
        | (UserJobPreference.auto_discovery_enabled.is_(True))
    )
    if not require_resume:
        stmt = (
            select(User.id)
            .outerjoin(UserJobPreference, UserJobPreference.user_id == User.id)
            .where(active_filter)
            .distinct()
        )
        return list((await session.execute(stmt)).scalars().all())
    # Parsed-ness is checked on the deserialized value: JSON columns can store
    # Python None as JSON 'null', which SQL IS NOT NULL would wrongly match.
    stmt = (
        select(User.id, Resume.parsed_json)
        .join(Resume, Resume.user_id == User.id)
        .outerjoin(UserJobPreference, UserJobPreference.user_id == User.id)
        .where(active_filter)
    )
    rows = (await session.execute(stmt)).all()
    return sorted({str(uid) for uid, parsed in rows if parsed})
