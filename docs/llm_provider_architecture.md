# LLM Provider Architecture

## 1. Design Principles
- **Provider-Independent Interface**: `LLMProvider` ([base.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/services/llm/base.py)) defines `generate_structured_metadata(extracted_text, document_context) -> LLMGenerationResult`.
- **Explicit Provider Selection (No Failover)**: `get_llm_provider()` ([factory.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/services/llm/factory.py)) instantiates strictly the provider configured in `LLM_PROVIDER` (`gemini` or `claude`). It **never** silently switches or fails over to another provider.
- **Strict Output Validation**: All provider responses pass through `parse_and_validate_ai_metadata()` which safely strips Markdown JSON fences when present, parses JSON, and validates with Pydantic v2 (`AIMetadataOutput`).

## 2. Supported Adapters
1. **Gemini (`GeminiMetadataAdapter`)** — [gemini_adapter.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/services/llm/gemini_adapter.py)
   - Uses official `google-genai` SDK (`google.genai.Client`).
   - Requests structured JSON (`response_mime_type="application/json"`, `response_schema=AIMetadataOutput`).
   - Default model: `gemini-2.5-flash` (`GEMINI_MODEL`).
2. **Claude (`ClaudeMetadataAdapter`)** — [claude_adapter.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/services/llm/claude_adapter.py)
   - Uses official `anthropic` SDK (`Anthropic`).
   - Default model: `claude-sonnet-5-6` (`ANTHROPIC_MODEL`).

## 3. Configuration
Configured via environment variables / `.env` in [config.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/core/config.py):

| Variable | Default | Description |
| --- | --- | --- |
| `LLM_PROVIDER` | `gemini` | Active provider (`gemini` or `claude`) |
| `GEMINI_API_KEY` | `None` | Google Gemini API key (`SecretStr`) |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model ID |
| `ANTHROPIC_API_KEY` | `None` | Anthropic API key (`SecretStr`) |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-20250514` | Claude model ID |
| `LLM_TIMEOUT_SECONDS` | `30.0` | Per-request timeout (seconds) |
| `LLM_MAX_RETRIES` | `2` | Controlled retries for transient/timeout errors |
| `LLM_MIN_CONFIDENCE` | `0.35` | Threshold for `low_confidence_warning` |
| `LLM_MIN_EXTRACTION_QUALITY` | `20.0` | Minimum extraction quality % before calling LLM |

## 4. Error Handling & Retries
- `LLMConfigurationError`: Missing API key or unsupported provider (non-retryable -> HTTP `503`).
- `LLMTimeoutError`: Request exceeded `LLM_TIMEOUT_SECONDS` (retryable up to `LLM_MAX_RETRIES` -> HTTP `504`).
- `LLMResponseValidationError`: Malformed JSON or Pydantic validation failure (non-retryable -> HTTP `502`).
- `LLMProviderError`: Transient network/5xx errors may retry; non-retryable API errors fail immediately (HTTP `502`).
