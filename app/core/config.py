from enum import StrEnum

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMProviderName(StrEnum):
    GEMINI = "gemini"
    CLAUDE = "claude"


class SupabaseSettings(BaseSettings):
    """Environment-backed Supabase configuration (never stores or logs secrets)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    supabase_url: str | None = None
    supabase_service_role_key: SecretStr | None = None

    @property
    def is_configured(self) -> bool:
        """Return True when both URL and service-role key are non-empty."""
        has_url = bool(self.supabase_url and self.supabase_url.strip())
        has_key = bool(
            self.supabase_service_role_key
            and self.supabase_service_role_key.get_secret_value().strip()
        )
        return has_url and has_key


class LLMSettings(BaseSettings):
    """Environment-backed LLM provider configuration with strict provider selection."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_provider: LLMProviderName = LLMProviderName.GEMINI
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-sonnet-5-6"

    llm_timeout_seconds: float = Field(default=30.0, gt=0.0, le=300.0)
    llm_max_retries: int = Field(default=2, ge=0, le=5)
    llm_min_confidence: float = Field(default=0.35, ge=0.0, le=1.0)
    llm_min_extraction_quality: float = Field(default=20.0, ge=0.0, le=100.0)
    llm_min_characters: int = Field(default=40, ge=1, le=10000)
    llm_max_input_chars: int = Field(default=24000, ge=500, le=200000)

    @property
    def is_active_provider_configured(self) -> bool:
        if self.llm_provider == LLMProviderName.GEMINI:
            return bool(self.gemini_api_key and self.gemini_api_key.get_secret_value().strip())
        if self.llm_provider == LLMProviderName.CLAUDE:
            return bool(
                self.anthropic_api_key and self.anthropic_api_key.get_secret_value().strip()
            )
        return False


def get_supabase_settings() -> SupabaseSettings:
    """Load Supabase settings from environment variables / local .env file."""
    return SupabaseSettings()


def get_llm_settings() -> LLMSettings:
    """Load LLM settings from environment variables / local .env file."""
    return LLMSettings()
