"""Application settings and Spark by Elenjical auto-detection."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_SPARK_BASE_URL = "https://appproxyspark-elenjicalsolutions.msappproxy.net/v1"
DEFAULT_SPARK_MODEL = "ornith-1.5-35b"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-4o"
DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"

DEFAULT_IGNORE_DIRS: list[str] = [
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
]

ProviderType = Literal["auto", "spark", "openai", "gemini", "groq"]
ResolvedProviderType = Literal["spark", "openai", "gemini", "groq"]
StreamMode = Literal["auto", "true", "false"]


def normalize_base_url(url: str) -> str:
    """Normalize base URL trailing slashes and ensure `/v1` is present when appropriate."""
    cleaned = url.strip().rstrip("/")
    if not cleaned:
        return ""
    lower = cleaned.lower()
    if lower.endswith("/v1") or "/v1beta" in lower:
        return cleaned
    return f"{cleaned}/v1"


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    LLM_PROVIDER: ProviderType = "auto"
    LLM_API_KEY: str = ""
    ELENJICAL_API_KEY: str = ""
    SPARK_API_KEY: str = ""

    LLM_BASE_URL: str = ""
    ELENJICAL_API_URL: str = ""

    LLM_MODEL: str = ""
    LLM_STREAM: StreamMode = "auto"
    LLM_TIMEOUT_SECONDS: float = 120.0
    LLM_REASONING_EFFORT: str = "low"

    MAX_EXPLORATION_ITERATIONS: int = Field(default=8, ge=1, le=50)
    MAX_FLOWS_TO_TRACE: int = Field(default=5, ge=1, le=20)
    IGNORE_DIRS: list[str] = Field(default_factory=lambda: list(DEFAULT_IGNORE_DIRS))

    # Resolved runtime attributes populated after validation
    resolved_provider: ResolvedProviderType = "openai"
    resolved_stream: bool = False

    @model_validator(mode="after")
    def _resolve_provider_and_defaults(self) -> Settings:
        # 1. Resolve API key fallbacks
        api_key = (
            self.LLM_API_KEY.strip()
            or self.ELENJICAL_API_KEY.strip()
            or self.SPARK_API_KEY.strip()
        )
        self.LLM_API_KEY = api_key

        # 2. Resolve raw base URL fallback
        raw_base_url = self.LLM_BASE_URL.strip() or self.ELENJICAL_API_URL.strip()
        raw_model = self.LLM_MODEL.strip()

        # 3. Auto-detect Spark vs other providers
        provider = self.LLM_PROVIDER
        if provider == "auto":
            is_spark = (
                api_key.startswith("ej_")
                or bool(self.ELENJICAL_API_KEY.strip())
                or bool(self.SPARK_API_KEY.strip())
                or "spark.elenjical" in raw_base_url.lower()
                or "appproxyspark-elenjicalsolutions.msappproxy.net" in raw_base_url.lower()
                or raw_model.lower().startswith("ornith")
                or raw_model.lower().startswith("elenjical/")
            )
            if is_spark:
                resolved: ResolvedProviderType = "spark"
            elif "generativelanguage.googleapis.com" in raw_base_url.lower() or raw_model.lower().startswith(
                "gemini"
            ):
                resolved = "gemini"
            elif "api.groq.com" in raw_base_url.lower():
                resolved = "groq"
            else:
                resolved = "openai"
        else:
            resolved = provider

        self.resolved_provider = resolved

        # 4. Strip leading `elenjical/` prefix from model names
        if raw_model.lower().startswith("elenjical/"):
            raw_model = raw_model.split("/", 1)[1].strip()

        # 5. Apply provider defaults for model and base URL
        if resolved == "spark":
            if not raw_base_url:
                raw_base_url = DEFAULT_SPARK_BASE_URL
            if not raw_model:
                raw_model = DEFAULT_SPARK_MODEL
        elif resolved == "gemini":
            if not raw_base_url:
                raw_base_url = DEFAULT_GEMINI_BASE_URL
            if not raw_model:
                raw_model = DEFAULT_GEMINI_MODEL
        elif resolved == "groq":
            if not raw_base_url:
                raw_base_url = DEFAULT_GROQ_BASE_URL
            if not raw_model:
                raw_model = DEFAULT_GROQ_MODEL
        else:
            if not raw_base_url:
                raw_base_url = DEFAULT_OPENAI_BASE_URL
            if not raw_model:
                raw_model = DEFAULT_OPENAI_MODEL

        self.LLM_BASE_URL = normalize_base_url(raw_base_url)
        self.LLM_MODEL = raw_model

        # 6. Resolve streaming behavior (`auto` -> True for Spark)
        if self.LLM_STREAM == "true":
            self.resolved_stream = True
        elif self.LLM_STREAM == "false":
            self.resolved_stream = False
        else:
            self.resolved_stream = resolved == "spark"

        return self

    @property
    def is_spark(self) -> bool:
        """Return True when the resolved provider is Spark by Elenjical."""
        return self.resolved_provider == "spark"


def get_settings() -> Settings:
    """Create and return a freshly loaded Settings instance."""
    return Settings()
