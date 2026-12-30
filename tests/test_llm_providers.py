import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from anthropic import APIConnectionError, APITimeoutError
import pytest

from app.core.config import LLMProviderName, LLMSettings
from app.schemas.ai_enrichment import AIMetadataOutput, SensitivitySuggestion
from app.services.llm.base import (
    LLMConfigurationError,
    LLMProviderError,
    LLMResponseValidationError,
    LLMTimeoutError,
    parse_and_validate_ai_metadata,
)
from app.services.llm.claude_adapter import ClaudeMetadataAdapter
from app.services.llm.factory import get_llm_provider
from app.services.llm.gemini_adapter import GeminiMetadataAdapter


VALID_METADATA_DICT = {
    "title": "Siemens Grid Automation Guide",
    "short_summary": "Technical overview of grid automation.",
    "detailed_summary": "Detailed operational guide for substation automation.",
    "document_type": "Technical Manual",
    "primary_category": "Engineering",
    "subcategories": ["Grid", "Automation", "Grid"],
    "keywords": ["substation", "IEC 61850", "substation"],
    "topics": ["Power Systems"],
    "department_suggestion": "Energy Automation",
    "language": "en",
    "named_entities": [
        {"name": "Siemens", "entity_type": "ORG", "evidence": "Siemens Grid"}
    ],
    "important_dates": [
        {"label": "Effective Date", "date_value": "2026-01-01", "evidence": "Effective 2026-01-01"}
    ],
    "sensitivity_suggestion": "internal",
    "confidence_scores": {"overall": 0.91, "title": 0.95, "summary": 0.9},
    "evidence": [{"field": "title", "excerpt": "Siemens Grid Automation Guide", "location": "Page 1"}],
    "insufficient_evidence_fields": [],
}


# --- Provider selection (strict, no failover) ---

def test_provider_factory_selects_gemini_only():
    settings = LLMSettings(
        _env_file=None,
        llm_provider=LLMProviderName.GEMINI,
        gemini_api_key="fake-gemini-key",
        anthropic_api_key="fake-claude-key",
    )
    with patch("app.services.llm.gemini_adapter.genai.Client"):
        provider = get_llm_provider(settings)
    assert isinstance(provider, GeminiMetadataAdapter)
    assert provider.provider_name == "gemini"


def test_provider_factory_selects_claude_only():
    settings = LLMSettings(
        _env_file=None,
        llm_provider=LLMProviderName.CLAUDE,
        gemini_api_key="fake-gemini-key",
        anthropic_api_key="fake-claude-key",
    )
    with patch("app.services.llm.claude_adapter.Anthropic"):
        provider = get_llm_provider(settings)
    assert isinstance(provider, ClaudeMetadataAdapter)
    assert provider.provider_name == "claude"


def test_provider_factory_does_not_failover_when_active_key_missing():
    settings = LLMSettings(
        _env_file=None,
        llm_provider=LLMProviderName.GEMINI,
        gemini_api_key=None,
        anthropic_api_key="fake-claude-key",
    )
    with pytest.raises(LLMConfigurationError, match="GEMINI_API_KEY"):
        get_llm_provider(settings)

    claude_settings = LLMSettings(
        _env_file=None,
        llm_provider=LLMProviderName.CLAUDE,
        gemini_api_key="fake-gemini-key",
        anthropic_api_key=None,
    )
    with pytest.raises(LLMConfigurationError, match="ANTHROPIC_API_KEY"):
        get_llm_provider(claude_settings)


# --- JSON parsing & Pydantic validation ---

def test_parse_valid_and_fenced_json_deduplicates_lists():
    fenced = f"```json\n{json.dumps(VALID_METADATA_DICT)}\n```"
    parsed = parse_and_validate_ai_metadata(fenced)
    assert isinstance(parsed, AIMetadataOutput)
    assert parsed.subcategories == ["Grid", "Automation"]
    assert parsed.keywords == ["substation", "IEC 61850"]
    assert parsed.sensitivity_suggestion == SensitivitySuggestion.INTERNAL


@pytest.mark.parametrize(
    "bad_output",
    [
        "",
        "   ",
        "{not valid json",
        "[1, 2, 3]",
        json.dumps({"title": "Missing confidence_scores"}),
        json.dumps({**VALID_METADATA_DICT, "confidence_scores": {"overall": 1.5}}),
        json.dumps({**VALID_METADATA_DICT, "sensitivity_suggestion": "top_secret_invalid"}),
    ],
)
def test_parse_rejects_malformed_or_invalid_responses(bad_output):
    with pytest.raises(LLMResponseValidationError):
        parse_and_validate_ai_metadata(bad_output)


# --- Gemini adapter tests ---

def test_gemini_adapter_success_and_token_usage():
    with patch("app.services.llm.gemini_adapter.genai.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.models.generate_content.return_value = SimpleNamespace(
            text=json.dumps(VALID_METADATA_DICT),
            usage_metadata=SimpleNamespace(
                prompt_token_count=120,
                candidates_token_count=80,
                total_token_count=200,
            ),
        )
        adapter = GeminiMetadataAdapter(api_key="fake-key", max_retries=1)
        result = adapter.generate_structured_metadata("Sample text", document_context={"file": "a.pdf"})

    assert result.provider == "gemini"
    assert result.parsed_metadata.title == "Siemens Grid Automation Guide"
    assert result.token_usage.total_tokens == 200


def test_gemini_adapter_retries_on_timeout_then_succeeds():
    with patch("app.services.llm.gemini_adapter.genai.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.models.generate_content.side_effect = [
            TimeoutError("Request timed out"),
            SimpleNamespace(text=json.dumps(VALID_METADATA_DICT), usage_metadata=None),
        ]
        with patch("app.services.llm.base.time.sleep"):
            adapter = GeminiMetadataAdapter(api_key="fake-key", max_retries=2)
            result = adapter.generate_structured_metadata("Sample text", document_context={})

    assert result.parsed_metadata.title == "Siemens Grid Automation Guide"
    assert mock_client.models.generate_content.call_count == 2


def test_gemini_adapter_raises_timeout_after_exhausting_retries():
    with patch("app.services.llm.gemini_adapter.genai.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value
        mock_client.models.generate_content.side_effect = TimeoutError("Timed out")
        with patch("app.services.llm.base.time.sleep"):
            adapter = GeminiMetadataAdapter(api_key="fake-key", max_retries=1)
            with pytest.raises(LLMTimeoutError):
                adapter.generate_structured_metadata("Sample text", document_context={})

    assert mock_client.models.generate_content.call_count == 2


# --- Claude adapter tests ---

def test_claude_adapter_success_and_token_usage():
    with patch("app.services.llm.claude_adapter.Anthropic") as mock_anthropic_cls:
        mock_client = mock_anthropic_cls.return_value
        mock_client.messages.create.return_value = SimpleNamespace(
            content=[SimpleNamespace(type="text", text=json.dumps(VALID_METADATA_DICT))],
            usage=SimpleNamespace(input_tokens=150, output_tokens=90),
        )
        adapter = ClaudeMetadataAdapter(api_key="fake-key", max_retries=1)
        result = adapter.generate_structured_metadata("Sample text", document_context={})

    assert result.provider == "claude"
    assert result.token_usage.input_tokens == 150
    assert result.token_usage.output_tokens == 90
    assert result.token_usage.total_tokens == 240


def test_claude_adapter_timeout_and_connection_failure():
    with patch("app.services.llm.claude_adapter.Anthropic") as mock_anthropic_cls:
        mock_client = mock_anthropic_cls.return_value
        mock_client.messages.create.side_effect = APITimeoutError(request=MagicMock())
        with patch("app.services.llm.base.time.sleep"):
            adapter = ClaudeMetadataAdapter(api_key="fake-key", max_retries=1)
            with pytest.raises(LLMTimeoutError):
                adapter.generate_structured_metadata("Sample text", document_context={})
        assert mock_client.messages.create.call_count == 2

        mock_client.messages.create.reset_mock()
        mock_client.messages.create.side_effect = APIConnectionError(request=MagicMock())
        with patch("app.services.llm.base.time.sleep"):
            with pytest.raises(LLMProviderError):
                adapter.generate_structured_metadata("Sample text", document_context={})
