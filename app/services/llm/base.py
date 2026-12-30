import json
import time
from typing import Any, Callable, Protocol, TypeVar, runtime_checkable

from pydantic import ValidationError

from app.schemas.ai_enrichment import AIMetadataOutput, LLMGenerationResult, LLMTokenUsage
from app.schemas.project_closure import ExtractedProjectKnowledge

T = TypeVar("T")


class LLMProviderError(RuntimeError):
    """Base error raised by an LLM provider adapter."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class LLMConfigurationError(LLMProviderError):
    """Raised when the configured LLM provider is missing required credentials or settings."""

    def __init__(self, message: str):
        super().__init__(message, retryable=False)


class LLMTimeoutError(LLMProviderError):
    """Raised when an LLM provider call exceeds the configured timeout."""

    def __init__(self, message: str):
        super().__init__(message, retryable=True)


class LLMResponseValidationError(LLMProviderError):
    """Raised when an LLM response is malformed JSON or fails Pydantic validation."""

    def __init__(self, message: str):
        super().__init__(message, retryable=False)


@runtime_checkable
class LLMProvider(Protocol):
    """Provider-independent interface for structured document metadata generation."""

    provider_name: str
    model_name: str

    def generate_structured_metadata(
        self,
        extracted_text: str,
        *,
        document_context: dict[str, Any],
    ) -> LLMGenerationResult: ...

    def generate_project_closure_knowledge(
        self,
        *,
        prompt: str,
    ) -> tuple[ExtractedProjectKnowledge, LLMTokenUsage, int]: ...


SYSTEM_PROMPT = (
    "You are an enterprise document metadata extraction engine. "
    "Analyze the provided document text and return ONLY a single valid JSON object "
    "conforming to the requested schema. "
    "CRITICAL RULES: "
    "1. Never invent or hallucinate missing facts. If evidence is insufficient, set the field to null "
    "(or 'unknown' for sensitivity_suggestion) and list the field name in insufficient_evidence_fields. "
    "2. Distinguish extracted facts from AI-generated suggestions. "
    "3. Include supporting evidence excerpts in the evidence array where practical. "
    "4. Provide calibrated confidence_scores between 0.0 and 1.0."
)


def build_enrichment_prompt(
    extracted_text: str,
    *,
    document_context: dict[str, Any],
    max_chars: int = 24000,
) -> str:
    """Build a bounded, evidence-focused prompt for structured metadata extraction."""
    truncated = extracted_text[:max_chars]
    schema_json = json.dumps(AIMetadataOutput.model_json_schema(), indent=2)
    context_json = json.dumps(document_context, default=str)

    return (
        f"{SYSTEM_PROMPT}\n\n"
        f"Document context:\n{context_json}\n\n"
        f"Target JSON Schema:\n{schema_json}\n\n"
        f"Document text (truncated to {len(truncated)} characters):\n"
        f"---BEGIN DOCUMENT---\n{truncated}\n---END DOCUMENT---\n\n"
        "Return ONLY valid JSON with no surrounding commentary."
    )


def _strip_json_code_fence(raw_text: str) -> str:
    """Safely unwrap a single Markdown ```json ... ``` fence if present."""
    stripped = raw_text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3 and lines[-1].strip() == "```":
            return "\n".join(lines[1:-1]).strip()
    return stripped


def parse_and_validate_ai_metadata(raw_text: str) -> AIMetadataOutput:
    """Parse JSON safely and validate strictly against AIMetadataOutput."""
    if not raw_text or not raw_text.strip():
        raise LLMResponseValidationError("LLM returned an empty response")

    candidate = _strip_json_code_fence(raw_text)
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise LLMResponseValidationError(f"LLM returned malformed JSON: {exc.msg}") from exc

    if not isinstance(parsed, dict):
        raise LLMResponseValidationError("LLM JSON response must be a JSON object")

    try:
        return AIMetadataOutput.model_validate(parsed)
    except ValidationError as exc:
        raise LLMResponseValidationError(
            f"LLM metadata failed schema validation ({exc.error_count()} errors)"
        ) from exc


PROJECT_CLOSURE_SYSTEM_PROMPT = (
    "You are an enterprise project closure knowledge-capture engine. "
    "Analyze the provided authorized project documents and return ONLY a single valid JSON object "
    "conforming to ExtractedProjectKnowledge. "
    "CRITICAL RULES: "
    "1. Every lesson MUST cite at least one verifiable source document in evidence_refs "
    "using the exact document_id (UUID) and filename provided. "
    "2. Never invent facts. List missing data in quality_evaluation.missing_information, "
    "conflicting statements in quality_evaluation.contradictions, "
    "potential duplicates in quality_evaluation.duplicate_signals, and "
    "insufficiently backed claims in quality_evaluation.weak_evidence_flags. "
    "3. Set quality_evaluation.is_sufficient_for_approval=false if critical information is missing, "
    "contradictions exist, or overall_confidence < 0.70. "
    "4. Return ONLY valid JSON with no surrounding commentary."
)


def build_project_closure_prompt(
    *,
    project_context: dict[str, Any],
    document_texts: list[dict[str, Any]],
    duplicate_matches: list[dict[str, Any]],
    max_chars: int = 24000,
) -> str:
    """Build a bounded, evidence-focused prompt for project-closure knowledge synthesis."""
    schema_json = json.dumps(ExtractedProjectKnowledge.model_json_schema(), indent=2)
    context_json = json.dumps(project_context, default=str)
    dups_json = json.dumps(duplicate_matches[:15], default=str)

    doc_blocks: list[str] = []
    remaining = max_chars
    for doc in document_texts:
        if remaining <= 0:
            break
        snippet = str(doc.get("text") or "")[: min(remaining, 6000)]
        remaining -= len(snippet)
        doc_blocks.append(
            f"Document ID: {doc['document_id']}\n"
            f"Filename: {doc['filename']}\n"
            f"Text:\n{snippet}"
        )

    joined_docs = "\n\n---\n\n".join(doc_blocks)
    return (
        f"{PROJECT_CLOSURE_SYSTEM_PROMPT}\n\n"
        f"Project context:\n{context_json}\n\n"
        f"Potential duplicate knowledge items already in platform:\n{dups_json}\n\n"
        f"Target JSON Schema:\n{schema_json}\n\n"
        f"Authorized Project Documents:\n{joined_docs}\n\n"
        "Return ONLY valid JSON."
    )


def parse_and_validate_project_knowledge(raw_text: str) -> ExtractedProjectKnowledge:
    """Parse JSON safely and validate strictly against ExtractedProjectKnowledge."""
    if not raw_text or not raw_text.strip():
        raise LLMResponseValidationError("LLM returned an empty project closure response")

    candidate = _strip_json_code_fence(raw_text)
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise LLMResponseValidationError(f"LLM returned malformed JSON: {exc.msg}") from exc

    if not isinstance(parsed, dict):
        raise LLMResponseValidationError("LLM project closure response must be a JSON object")

    try:
        return ExtractedProjectKnowledge.model_validate(parsed)
    except ValidationError as exc:
        raise LLMResponseValidationError(
            f"Project closure knowledge failed schema validation ({exc.error_count()} errors)"
        ) from exc


def execute_with_retries(
    operation: Callable[[], T],
    *,
    max_retries: int,
    base_delay_seconds: float = 0.25,
) -> T:
    """Execute `operation` with controlled retries for transient/timeout errors only."""
    attempt = 0
    while True:
        try:
            return operation()
        except LLMProviderError as exc:
            if not exc.retryable or attempt >= max_retries:
                raise
            attempt += 1
            if base_delay_seconds > 0:
                time.sleep(base_delay_seconds * (2 ** (attempt - 1)))
