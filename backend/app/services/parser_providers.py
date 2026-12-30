"""Resume parser provider abstraction (resume-intelligence Phase 9).

Local-first: the built-in hybrid parser is the default and everything
works without any third-party service. Affinda / RChilli are optional,
configuration-driven integrations behind one interface:

    ResumeParserProvider.parse_resume(content, file_ext) -> ProviderResult
    ResumeParserProvider.validate_response(...)
    ResumeParserProvider.normalize_response(...)
    ResumeParserProvider.get_provider_status()

Privacy rules enforced here (not left to callers):
  * ``settings.RESUME_PARSER_ALLOW_EXTERNAL`` must be True before any
    outbound request is made;
  * provider selection is config-driven (``RESUME_PARSER_PROVIDER``), never
    per-request client input;
  * third-party output is normalized into the same canonical pipeline as
    the local parser — it can never change scoring semantics;
  * logs never contain resume content, only sizes and statuses.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import httpx

from app.config import settings
from app.services.extraction import ExtractionResult, extract_document
from app.services.llm_json import parse_llm_json

logger = logging.getLogger("skillgraph.parser_providers")

PROVIDER_LOCAL = "local"
PROVIDER_AFFINDA = "affinda"
PROVIDER_RCHILLI = "rchilli"


class ProviderError(RuntimeError):
    """Provider failure; message is safe to surface (no resume content)."""


class ProviderConsentError(ProviderError):
    """External processing attempted without the consent flag."""


@dataclass
class ProviderResult:
    provider: str
    extraction: ExtractionResult
    # Normalized candidate fields (may be partial — merged downstream).
    fields: dict = field(default_factory=dict)
    raw_response: dict | None = None
    warnings: list[str] = field(default_factory=list)
    used_external: bool = False


class ResumeParserProvider(ABC):
    name: str = "base"
    external: bool = False

    @abstractmethod
    def parse_resume(self, content: bytes, file_ext: str) -> ProviderResult:
        """Parse document bytes into a normalized ProviderResult."""

    def validate_response(self, payload: dict) -> bool:
        return isinstance(payload, dict)

    def normalize_response(self, payload: dict) -> dict:
        return payload if isinstance(payload, dict) else {}

    def get_provider_status(self) -> dict:
        return {"provider": self.name, "external": self.external, "configured": True}


class LocalParserProvider(ResumeParserProvider):
    """The built-in pipeline: extraction + LLM enrichment, no third parties."""

    name = PROVIDER_LOCAL
    external = False

    def parse_resume(self, content: bytes, file_ext: str) -> ProviderResult:
        extraction = extract_document(content, file_ext)
        return ProviderResult(provider=self.name, extraction=extraction)


class AffindaParserProvider(ResumeParserProvider):
    """Affinda Resume Parser (v3). Optional; requires AFFINDA_API_KEY."""

    name = PROVIDER_AFFINDA
    external = True

    def __init__(self, api_key: str | None = None, base_url: str | None = None):
        self._api_key = api_key or settings.AFFINDA_API_KEY
        self._base_url = (base_url or settings.AFFINDA_BASE_URL).rstrip("/")

    def get_provider_status(self) -> dict:
        return {
            "provider": self.name,
            "external": True,
            "configured": bool(self._api_key),
            "consent": settings.RESUME_PARSER_ALLOW_EXTERNAL,
        }

    def _check_consent(self) -> None:
        if not settings.RESUME_PARSER_ALLOW_EXTERNAL:
            raise ProviderConsentError(
                "External resume processing is disabled (RESUME_PARSER_ALLOW_EXTERNAL=false)"
            )
        if not self._api_key:
            raise ProviderError("Affinda API key is not configured")

    def parse_resume(self, content: bytes, file_ext: str) -> ProviderResult:
        self._check_consent()
        # Always produce local extraction metadata first: the resume never
        # leaves the app unread, and OCR fallback stays available offline.
        extraction = extract_document(content, file_ext)
        payload = self._request(content, file_ext)
        if not self.validate_response(payload):
            raise ProviderError("Affinda returned an unexpected response shape")
        fields = self.normalize_response(payload)
        return ProviderResult(
            provider=self.name,
            extraction=extraction,
            fields=fields,
            raw_response=payload,
            used_external=True,
            warnings=["Parsed via external provider Affinda; fields merged only when traceable"],
        )

    def _request(self, content: bytes, file_ext: str) -> dict:
        mime = {
            "pdf": "application/pdf",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "doc": "application/msword",
            "txt": "text/plain",
        }.get(file_ext, "application/octet-stream")
        last_error: Exception | None = None
        for attempt in range(max(1, settings.PARSER_MAX_RETRIES + 1)):
            try:
                with httpx.Client(timeout=settings.PARSER_TIMEOUT_SECONDS) as client:
                    resp = client.post(
                        f"{self._base_url}/resumes",
                        headers={"Authorization": f"Bearer {self._api_key}"},
                        files={"file": (f"resume.{file_ext}", content, mime)},
                        data={"wait": "true"},
                    )
                if resp.status_code == 429:
                    raise ProviderError("Affinda rate limit reached; try again later")
                resp.raise_for_status()
                return resp.json()
            except ProviderError:
                raise
            except (httpx.TimeoutException, httpx.HTTPError) as exc:
                last_error = exc
                logger.warning("Affinda attempt %s failed: %s", attempt + 1, type(exc).__name__)
        raise ProviderError(f"Affinda request failed after retries ({type(last_error).__name__})")

    def normalize_response(self, payload: dict) -> dict:
        """Map Affinda v3 fields into candidate canonical fields."""
        data = payload.get("data", payload) if isinstance(payload, dict) else {}
        if not isinstance(data, dict):
            return {}
        name = data.get("candidateName") or {}
        if isinstance(name, dict):
            name = name.get("raw")
        out: dict = {}
        if name:
            out["contact"] = {"name": str(name)}
        email = data.get("email") or {}
        if isinstance(email, dict):
            email = email.get("raw") or email.get("emails", [None])[0] if email.get("emails") else email.get("raw")
        if email:
            out.setdefault("contact", {})["email"] = str(email)
        phone = data.get("phoneNumber") or {}
        if isinstance(phone, dict):
            phone = phone.get("raw")
        if phone:
            out.setdefault("contact", {})["phone"] = str(phone)
        location = data.get("location") or {}
        if isinstance(location, dict):
            loc_text = location.get("formattedText") or location.get("municipality")
            if loc_text:
                out.setdefault("contact", {})["location"] = str(loc_text)
        summary = data.get("summary")
        if isinstance(summary, dict):
            summary = summary.get("raw")
        if summary:
            out["summary"] = str(summary)
        skills = data.get("skill") or []
        if isinstance(skills, list):
            out["skills"] = [
                str((s or {}).get("name") if isinstance(s, dict) else s)
                for s in skills if s
            ][:60]
        education = data.get("education") or []
        if isinstance(education, list):
            out["education"] = [
                {
                    "institution": str(((e or {}).get("organization") or {}).get("raw", "")) if isinstance(e, dict) else "",
                    "degree": str(((e or {}).get("accreditation") or {}).get("education", "")) if isinstance(e, dict) else "",
                }
                for e in education if isinstance(e, dict)
            ][:10]
        experience = data.get("workExperience") or []
        if isinstance(experience, list):
            out["experience"] = [
                {
                    "title": str(((w or {}).get("jobTitle") or {}).get("raw", "")) if isinstance(w, dict) else "",
                    "company": str(((w or {}).get("organization") or {}).get("raw", "")) if isinstance(w, dict) else "",
                    "dates": " - ".join(filter(None, [
                        str((w or {}).get("startDate", ""))[:10] if isinstance(w, dict) else "",
                        str((w or {}).get("endDate", ""))[:10] if isinstance(w, dict) else "",
                    ])),
                }
                for w in experience if isinstance(w, dict)
            ][:15]
        return out


class RChilliParserProvider(ResumeParserProvider):
    """RChilli Resume Parser (REST). Optional; requires RCHILLI_API_KEY."""

    name = PROVIDER_RCHILLI
    external = True

    def __init__(self, api_key: str | None = None, account_key: str | None = None,
                 base_url: str | None = None):
        self._api_key = api_key or settings.RCHILLI_API_KEY
        self._account_key = account_key or settings.RCHILLI_ACCOUNT_KEY
        self._base_url = (base_url or settings.RCHILLI_BASE_URL).rstrip("/")

    def get_provider_status(self) -> dict:
        return {
            "provider": self.name,
            "external": True,
            "configured": bool(self._api_key and self._account_key),
            "consent": settings.RESUME_PARSER_ALLOW_EXTERNAL,
        }

    def _check_consent(self) -> None:
        if not settings.RESUME_PARSER_ALLOW_EXTERNAL:
            raise ProviderConsentError(
                "External resume processing is disabled (RESUME_PARSER_ALLOW_EXTERNAL=false)"
            )
        if not (self._api_key and self._account_key):
            raise ProviderError("RChilli API/account keys are not configured")

    def parse_resume(self, content: bytes, file_ext: str) -> ProviderResult:
        self._check_consent()
        extraction = extract_document(content, file_ext)
        payload = self._request(content, file_ext)
        if not self.validate_response(payload):
            raise ProviderError("RChilli returned an unexpected response shape")
        return ProviderResult(
            provider=self.name,
            extraction=extraction,
            fields=self.normalize_response(payload),
            raw_response=payload,
            used_external=True,
            warnings=["Parsed via external provider RChilli; fields merged only when traceable"],
        )

    def _request(self, content: bytes, file_ext: str) -> dict:
        import base64

        encoded = base64.b64encode(content).decode("ascii")
        body = {
            "resumeData": {
                "ResumeData": encoded,
                "FileType": file_ext.upper(),
            },
            "userKey": self._api_key,
            "accountKey": self._account_key,
            "version": "8.0.0",
        }
        last_error: Exception | None = None
        for attempt in range(max(1, settings.PARSER_MAX_RETRIES + 1)):
            try:
                with httpx.Client(timeout=settings.PARSER_TIMEOUT_SECONDS) as client:
                    resp = client.post(f"{self._base_url}/parser/resume", json=body)
                if resp.status_code == 429:
                    raise ProviderError("RChilli rate limit reached; try again later")
                resp.raise_for_status()
                return resp.json()
            except ProviderError:
                raise
            except (httpx.TimeoutException, httpx.HTTPError) as exc:
                last_error = exc
                logger.warning("RChilli attempt %s failed: %s", attempt + 1, type(exc).__name__)
        raise ProviderError(f"RChilli request failed after retries ({type(last_error).__name__})")

    def validate_response(self, payload: dict) -> bool:
        return isinstance(payload, dict) and "ResumeParserData" in payload

    def normalize_response(self, payload: dict) -> dict:
        data = payload.get("ResumeParserData", {}) if isinstance(payload, dict) else {}
        if not isinstance(data, dict):
            return {}
        out: dict = {}
        contact = {}
        if data.get("FirstName") or data.get("LastName"):
            contact["name"] = " ".join(filter(None, [data.get("FirstName"), data.get("LastName")]))
        if data.get("Email"):
            contact["email"] = str(data["Email"])
        if data.get("Phone"):
            contact["phone"] = str(data["Phone"])
        if contact:
            out["contact"] = contact
        if data.get("Summary"):
            out["summary"] = str(data["Summary"])
        skills = data.get("SkillZone") or {}
        skill_list = skills.get("Skill") if isinstance(skills, dict) else None
        if isinstance(skill_list, list):
            out["skills"] = [str(s) for s in skill_list if s][:60]
        return out


_PROVIDERS: dict[str, ResumeParserProvider] = {}


def get_provider(name: str | None = None) -> ResumeParserProvider:
    """Resolve the configured provider. Selection is config-driven only."""
    chosen = (name or settings.RESUME_PARSER_PROVIDER or PROVIDER_LOCAL).lower()
    if chosen not in {PROVIDER_LOCAL, PROVIDER_AFFINDA, PROVIDER_RCHILLI}:
        logger.warning("Unknown parser provider %r; falling back to local", chosen)
        chosen = PROVIDER_LOCAL
    if chosen not in _PROVIDERS:
        if chosen == PROVIDER_AFFINDA:
            _PROVIDERS[chosen] = AffindaParserProvider()
        elif chosen == PROVIDER_RCHILLI:
            _PROVIDERS[chosen] = RChilliParserProvider()
        else:
            _PROVIDERS[chosen] = LocalParserProvider()
    return _PROVIDERS[chosen]


def all_provider_statuses() -> list[dict]:
    return [
        LocalParserProvider().get_provider_status(),
        AffindaParserProvider().get_provider_status(),
        RChilliParserProvider().get_provider_status(),
    ]
