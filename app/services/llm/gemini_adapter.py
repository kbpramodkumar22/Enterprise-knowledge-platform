import time
from typing import Any

from google import genai
from google.genai import types

from app.schemas.ai_enrichment import AIMetadataOutput, LLMGenerationResult, LLMTokenUsage
from app.schemas.project_closure import ExtractedProjectKnowledge
from app.services.llm.base import (
    LLMConfigurationError,
    LLMProviderError,
    LLMTimeoutError,
    build_enrichment_prompt,
    execute_with_retries,
    parse_and_validate_ai_metadata,
    parse_and_validate_project_knowledge,
)


def _is_timeout_exception(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    name = type(exc).__name__.lower()
    msg = str(exc).lower()
    return "timeout" in name or "timed out" in msg or "deadline" in msg


class GeminiMetadataAdapter:
    """Google Gemini adapter using the official `google-genai` SDK."""

    provider_name = "gemini"

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str = "gemini-2.5-flash",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        max_input_chars: int = 24000,
    ):
        if not api_key or not api_key.strip():
            raise LLMConfigurationError("GEMINI_API_KEY is required for Gemini provider")
        self.model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._max_input_chars = max_input_chars
        self._client = genai.Client(
            api_key=api_key.strip(),
            http_options=types.HttpOptions(timeout=max(1000, int(timeout_seconds * 1000))),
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
                response = self._client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.1,
                        response_mime_type="application/json",
                        response_schema=AIMetadataOutput,
                    ),
                )
            except Exception as exc:
                if _is_timeout_exception(exc):
                    raise LLMTimeoutError(
                        f"Gemini request timed out after {self._timeout_seconds}s"
                    ) from exc
                raise LLMProviderError(
                    f"Gemini API error ({type(exc).__name__})",
                    retryable=True,
                ) from exc

            latency_ms = int((time.perf_counter() - start) * 1000)
            raw_text = getattr(response, "text", None) or ""
            parsed = parse_and_validate_ai_metadata(raw_text)

            usage_meta = getattr(response, "usage_metadata", None)
            token_usage = LLMTokenUsage(
                input_tokens=getattr(usage_meta, "prompt_token_count", None),
                output_tokens=getattr(usage_meta, "candidates_token_count", None),
                total_tokens=getattr(usage_meta, "total_token_count", None),
            )

            return LLMGenerationResult(
                provider=self.provider_name,
                model=self.model_name,
                parsed_metadata=parsed,
                token_usage=token_usage,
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
                response = self._client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.1,
                        response_mime_type="application/json",
                        response_schema=ExtractedProjectKnowledge,
                    ),
                )
            except Exception as exc:
                if _is_timeout_exception(exc):
                    raise LLMTimeoutError(
                        f"Gemini request timed out after {self._timeout_seconds}s"
                    ) from exc
                raise LLMProviderError(
                    f"Gemini API error ({type(exc).__name__})",
                    retryable=True,
                ) from exc

            latency_ms = int((time.perf_counter() - start) * 1000)
            raw_text = getattr(response, "text", None) or ""
            parsed = parse_and_validate_project_knowledge(raw_text)
            usage_meta = getattr(response, "usage_metadata", None)
            token_usage = LLMTokenUsage(
                input_tokens=getattr(usage_meta, "prompt_token_count", None),
                output_tokens=getattr(usage_meta, "candidates_token_count", None),
                total_tokens=getattr(usage_meta, "total_token_count", None),
            )
            return parsed, token_usage, latency_ms

        return execute_with_retries(_call, max_retries=self._max_retries)
