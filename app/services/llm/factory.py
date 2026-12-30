from app.core.config import LLMProviderName, LLMSettings, get_llm_settings
from app.services.llm.base import LLMConfigurationError, LLMProvider
from app.services.llm.claude_adapter import ClaudeMetadataAdapter
from app.services.llm.gemini_adapter import GeminiMetadataAdapter


def get_llm_provider(settings: LLMSettings | None = None) -> LLMProvider:
    """
    Instantiate the explicitly configured LLM provider.
    Never performs automatic failover or silent provider switching.
    """
    resolved = settings or get_llm_settings()

    if resolved.llm_provider == LLMProviderName.GEMINI:
        api_key = (
            resolved.gemini_api_key.get_secret_value()
            if resolved.gemini_api_key is not None
            else ""
        )
        if not api_key.strip():
            raise LLMConfigurationError(
                "LLM_PROVIDER is set to 'gemini' but GEMINI_API_KEY is not configured."
            )
        return GeminiMetadataAdapter(
            api_key=api_key,
            model_name=resolved.gemini_model,
            timeout_seconds=resolved.llm_timeout_seconds,
            max_retries=resolved.llm_max_retries,
            max_input_chars=resolved.llm_max_input_chars,
        )

    if resolved.llm_provider == LLMProviderName.CLAUDE:
        api_key = (
            resolved.anthropic_api_key.get_secret_value()
            if resolved.anthropic_api_key is not None
            else ""
        )
        if not api_key.strip():
            raise LLMConfigurationError(
                "LLM_PROVIDER is set to 'claude' but ANTHROPIC_API_KEY is not configured."
            )
        return ClaudeMetadataAdapter(
            api_key=api_key,
            model_name=resolved.anthropic_model,
            timeout_seconds=resolved.llm_timeout_seconds,
            max_retries=resolved.llm_max_retries,
            max_input_chars=resolved.llm_max_input_chars,
        )

    raise LLMConfigurationError(f"Unsupported LLM_PROVIDER: {resolved.llm_provider}")
