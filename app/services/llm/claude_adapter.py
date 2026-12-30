import time
from typing import Any

from anthropic import APIConnectionError, APIError, APITimeoutError, Anthropic

from app.schemas.ai_enrichment import LLMGenerationResult, LLMTokenUsage
from app.schemas.project_closure import ExtractedProjectKnowledge
from app.services.llm.base import (
    PROJECT_CLOSURE_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
    LLMConfigurationError,
    LLMProviderError,
    LLMTimeoutError,
    build_enrichment_prompt,
    execute_with_retries,
    parse_and_validate_ai_metadata,
    parse_and_validate_project_knowledge,
)


class ClaudeMetadataAdapter:
    """Anthropic Claude adapter using the official `anthropic` SDK."""

    provider_name = "claude"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "claude-sonnet-5-6",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        max_input_chars: int = 24000,
    ):
        if not api_key or not api_key.strip():
            raise LLMConfigurationError("ANTHROPIC_API_KEY is required for Claude provider")
        self.model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._max_input_chars = max_input_chars
        self._client = Anthropic(
            api_key=api_key.strip(),
            timeout=timeout_seconds,
            max_retries=0,
        )

    def generate_structured_metadata(
        self,
        extracted_text: str,
        *,
        document_context: dict[str, Any],
    ) -> LLMGenerationResult:
        prompt = build_enrichment_prompt(
            extracted_text,
            document_context=document_context,
            max_chars=self._max_input_chars,
        )

        def _call() -> LLMGenerationResult:
            start = time.perf_counter()
            try:
                response = self._client.messages.create(
                    model=self.model_name,
                    max_tokens=2048,
                    system=SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": prompt}],
                )
            except (APITimeoutError, TimeoutError) as exc:
                raise LLMTimeoutError(
                    f"Claude request timed out after {self._timeout_seconds}s"
                ) from exc
            except APIConnectionError as exc:
                raise LLMProviderError(
                    "Claude connection error",
                    retryable=True,
                ) from exc
            except APIError as exc:
                status = getattr(exc, "status_code", None)
                retryable = status in {429, 500, 502, 503, 504}
                raise LLMProviderError(
                    f"Claude API error (status={status})",
                    retryable=retryable,
                ) from exc
            except Exception as exc:
                raise LLMProviderError(
                    f"Claude unexpected error ({type(exc).__name__})",
                    retryable=False,
                ) from exc

            latency_ms = int((time.perf_counter() - start) * 1000)
            blocks = getattr(response, "content", []) or []
            raw_text = "\n".join(
                getattr(block, "text", "")
                for block in blocks
                if getattr(block, "type", None) == "text"
            )
            parsed = parse_and_validate_ai_metadata(raw_text)

            usage = getattr(response, "usage", None)
            in_tokens = getattr(usage, "input_tokens", None)
            out_tokens = getattr(usage, "output_tokens", None)
            total = (
                (in_tokens or 0) + (out_tokens or 0)
                if in_tokens is not None or out_tokens is not None
                else None
            )

            return LLMGenerationResult(
                provider=self.provider_name,
                model=self.model_name,
                parsed_metadata=parsed,
                token_usage=LLMTokenUsage(
                    input_tokens=in_tokens,
                    output_tokens=out_tokens,
                    total_tokens=total,
                ),
                latency_ms=latency_ms,
            )

        return execute_with_retries(_call, max_retries=self._max_retries)

    def generate_project_closure_knowledge(
        self,
        *,
        prompt: str,
    ) -> tuple[ExtractedProjectKnowledge, LLMTokenUsage, int]:
        def _call() -> tuple[ExtractedProjectKnowledge, LLMTokenUsage, int]:
            start = time.perf_counter()
            try:
                response = self._client.messages.create(
                    model=self.model_name,
                    max_tokens=4096,
                    system=PROJECT_CLOSURE_SYSTEM_PROMPT,
                    messages=[{"role": "user", "content": prompt}],
                )
            except (APITimeoutError, TimeoutError) as exc:
                raise LLMTimeoutError(
                    f"Claude request timed out after {self._timeout_seconds}s"
                ) from exc
            except APIConnectionError as exc:
                raise LLMProviderError("Claude connection error", retryable=True) from exc
            except APIError as exc:
                status = getattr(exc, "status_code", None)
                retryable = status in {429, 500, 502, 503, 504}
                raise LLMProviderError(
                    f"Claude API error (status={status})",
                    retryable=retryable,
                ) from exc
            except Exception as exc:
                raise LLMProviderError(
                    f"Claude unexpected error ({type(exc).__name__})",
                    retryable=False,
                ) from exc

            latency_ms = int((time.perf_counter() - start) * 1000)
            blocks = getattr(response, "content", []) or []
            raw_text = "\n".join(
                getattr(block, "text", "")
                for block in blocks
                if getattr(block, "type", None) == "text"
            )
            parsed = parse_and_validate_project_knowledge(raw_text)
            usage = getattr(response, "usage", None)
            in_tok = getattr(usage, "input_tokens", None)
            out_tok = getattr(usage, "output_tokens", None)
            token_usage = LLMTokenUsage(
                input_tokens=in_tok,
                output_tokens=out_tok,
                total_tokens=(in_tok + out_tok) if (in_tok is not None and out_tok is not None) else None,
            )
            return parsed, token_usage, latency_ms

        return execute_with_retries(_call, max_retries=self._max_retries)
