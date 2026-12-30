import pytest

from app.core.config import LLMProviderName, get_llm_settings
from app.services.llm.factory import get_llm_provider


@pytest.mark.live
@pytest.mark.skipif(
    not (
        get_llm_settings().gemini_api_key
        and get_llm_settings().gemini_api_key.get_secret_value().strip()
    ),
    reason="GEMINI_API_KEY not configured in environment/.env",
)
def test_live_gemini_smoke_enrichment():
    settings = get_llm_settings().model_copy(update={"llm_provider": LLMProviderName.GEMINI})
    provider = get_llm_provider(settings)
    result = provider.generate_structured_metadata(
        "Siemens Energy Technical Bulletin 2026-04: Substation Transformer Maintenance Policy. "
        "Effective Date: 2026-04-01. Author: Grid Operations Engineering.",
        document_context={"original_filename": "smoke.pdf", "file_format": "PDF"},
    )
    assert result.provider == "gemini"
    assert result.parsed_metadata.confidence_scores.overall >= 0.0


@pytest.mark.live
@pytest.mark.skipif(
    not (
        get_llm_settings().anthropic_api_key
        and get_llm_settings().anthropic_api_key.get_secret_value().strip()
    ),
    reason="ANTHROPIC_API_KEY not configured in environment/.env",
)
def test_live_claude_smoke_enrichment():
    settings = get_llm_settings().model_copy(update={"llm_provider": LLMProviderName.CLAUDE})
    provider = get_llm_provider(settings)
    result = provider.generate_structured_metadata(
        "Siemens Energy Technical Bulletin 2026-04: Substation Transformer Maintenance Policy. "
        "Effective Date: 2026-04-01. Author: Grid Operations Engineering.",
        document_context={"original_filename": "smoke.pdf", "file_format": "PDF"},
    )
    assert result.provider == "claude"
    assert result.parsed_metadata.confidence_scores.overall >= 0.0
