from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    PROJECT_NAME: str = "Skillgraph"
    API_V1_PREFIX: str = "/api/v1"

    DATABASE_URL: str = "sqlite+aiosqlite:///./career_agent.db"

    JWT_SECRET_KEY: str = "change-me-in-production-use-a-real-secret"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    LLM_PROVIDER: str = "ollama"
    LLM_MODEL: str = "llama3.2"
    LLM_BASE_URL: str = "http://localhost:11434"

    # Phase 4.1: LLM re-ranking of matched jobs (validated permutation;
    # any failure falls back to the deterministic score order).
    LLM_RERANK_ENABLED: bool = True
    LLM_RERANK_TOP_N: int = 10

    REDIS_URL: str = "redis://localhost:6379/0"

    CHROMA_PERSIST_DIR: str = "./data/chroma"

    EMBED_MODEL: str = "nomic-embed-text"
    RAG_TOP_K: int = 4

    MAX_UPLOAD_SIZE_MB: int = 10

    # Phase 4.6: optional premium job source. Adzuna is skipped entirely
    # when either key is unset — the free sources never depend on it.
    ADZUNA_APP_ID: str = ""
    ADZUNA_APP_KEY: str = ""
    ADZUNA_COUNTRY: str = "in"  # ISO 3166 country code in the API path

    # --- Aggregation engine: company ATS job boards (official public APIs) ---
    # Comma-separated company board tokens / handles to follow. Empty means
    # the connector reports itself unconfigured and is skipped — never faked.
    GREENHOUSE_BOARDS: str = ""
    LEVER_COMPANIES: str = ""
    ASHBY_ORGS: str = ""
    SMARTRECRUITERS_COMPANIES: str = ""

    # --- Aggregation engine: sync schedule (defaults; never exceed provider
    # rate limits, and per-source isolation always applies) ---
    SYNC_NEW_JOBS_ENABLED: bool = True
    SYNC_NEW_JOBS_EVERY_HOURS: int = 6
    SYNC_VERIFY_ENABLED: bool = True
    SYNC_VERIFY_EVERY_HOURS: int = 24
    SYNC_EXPIRE_DAILY: bool = True
    SYNC_PER_SOURCE_LIMIT: int = 25

    # --- Aggregation engine: connected portals (OAuth 2.0) ---
    # Client credentials live in the environment only; tokens are stored
    # encrypted and never logged or returned. A connection never implies
    # job-data access — see portal_connections.PROVIDERS.
    OAUTH_ENCRYPTION_KEY: str = ""
    LINKEDIN_CLIENT_ID: str = ""
    LINKEDIN_CLIENT_SECRET: str = ""
    LINKEDIN_REDIRECT_URI: str = "http://localhost:3000/portals/callback/linkedin"
    INDEED_CLIENT_ID: str = ""
    INDEED_CLIENT_SECRET: str = ""
    NAUKRI_CLIENT_ID: str = ""
    NAUKRI_CLIENT_SECRET: str = ""

    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_DEFAULT: str = "60/minute"
    RATE_LIMIT_AUTH: str = "10/minute"
    # Per-user limits on expensive (LLM / upstream-API) endpoints (security.md §7).
    RATE_LIMIT_LLM: str = "10/minute"      # resume parse, drafting, gap analysis, rerun
    RATE_LIMIT_SEARCH: str = "20/minute"   # external job-source fan-out

    # Non-dev deployments must override this (security.md §3).
    ENV: str = "development"

    # Comma-separated browser origins allowed by CORS (security.md §10).
    ALLOWED_ORIGINS: str = "http://localhost:3000"

    # --- Automated daily job discovery (Phase 1) ---
    DAILY_DISCOVERY_ENABLED: bool = True
    DAILY_DISCOVERY_HOUR: int = 7          # local time in DAILY_DISCOVERY_TIMEZONE
    DAILY_DISCOVERY_MINUTE: int = 0
    DAILY_DISCOVERY_TIMEZONE: str = "Asia/Kolkata"
    DAILY_DISCOVERY_LIMIT_PER_SOURCE: int = 25
    # Daily report refresh (local time); discovery also upserts today's report.
    DAILY_REPORT_ENABLED: bool = True
    DAILY_REPORT_HOUR: int = 21
    DAILY_REPORT_MINUTE: int = 0

    # Listing freshness & source resilience.
    JOB_STALE_AFTER_DAYS: int = 60
    SOURCE_MAX_RETRIES: int = 2
    SOURCE_RETRY_BACKOFF_SECONDS: float = 0.5
    SOURCE_RATE_LIMIT_DELAY_SECONDS: float = 1.0

    # --- Eligibility & suitability scoring (Phase 3) ---
    # Weights are configurable; they are normalised if they do not sum to 1.
    MATCH_WEIGHT_SKILL: float = 0.30
    MATCH_WEIGHT_ROLE: float = 0.20
    MATCH_WEIGHT_EXPERIENCE: float = 0.15
    MATCH_WEIGHT_EDUCATION: float = 0.10
    MATCH_WEIGHT_LOCATION: float = 0.10
    MATCH_WEIGHT_EMPLOYMENT: float = 0.10
    MATCH_WEIGHT_FRESHNESS: float = 0.05
    MATCH_THRESHOLD_EXCELLENT: float = 80.0
    MATCH_THRESHOLD_STRONG: float = 65.0
    MATCH_THRESHOLD_MODERATE: float = 45.0
    MATCH_INELIGIBLE_CAP: float = 20.0
    # Optional LLM explanation during discovery (never required; cached per match).
    DISCOVERY_LLM_RERANK: bool = False

    # --- Generated documents (Phase 4) ---
    GENERATED_DOCS_DIR: str = "./data/generated"

    # --- Resume intelligence: uploaded originals (kept for reparse) ---
    UPLOADS_DIR: str = "./data/uploads"

    # --- Resume intelligence: extraction (Phase 1) ---
    RESUME_OCR_ENABLED: bool = True          # OCR only fires when the quality gate fails
    RESUME_OCR_MAX_PAGES: int = 5            # resource limit for OCR runs
    RESUME_OCR_DPI: int = 150                # rasterization DPI for OCR
    RESUME_MIN_CHARS_PER_PAGE: int = 120     # below this a page looks "empty"

    # --- Resume intelligence: parsing providers (Phase 9) ---
    # local = built-in hybrid parser (default, no network). Commercial
    # providers are strictly optional and require consent to send resumes
    # to a third party.
    RESUME_PARSER_PROVIDER: str = "local"
    RESUME_PARSER_ALLOW_EXTERNAL: bool = False  # explicit user/ops consent gate
    AFFINDA_API_KEY: str = ""
    AFFINDA_BASE_URL: str = "https://api.affinda.com/v3"
    RCHILLI_API_KEY: str = ""
    RCHILLI_ACCOUNT_KEY: str = ""
    RCHILLI_BASE_URL: str = "https://rest.rchilli.com"
    PARSER_TIMEOUT_SECONDS: float = 45.0
    PARSER_MAX_RETRIES: int = 2

    # --- Resume intelligence: quality & ATS weights ---
    # JSON objects; validated + normalized by app.services.scoring.
    # Keys must match the category ids in scoring.CATEGORY registry.
    QUALITY_WEIGHTS_JSON: str = ""
    ATS_WEIGHTS_JSON: str = ""

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()

# Fail fast outside development if the JWT secret is still the default —
# a known secret means anyone can mint tokens for any user (security.md §3).
_DEFAULT_JWT_SECRET = "change-me-in-production-use-a-real-secret"
if settings.ENV != "development" and settings.JWT_SECRET_KEY == _DEFAULT_JWT_SECRET:
    raise RuntimeError(
        "JWT_SECRET_KEY is still the insecure default; set a unique secret "
        "(e.g. `python -c \"import secrets; print(secrets.token_urlsafe(64))\"`) "
        "before deploying with ENV != development."
    )
