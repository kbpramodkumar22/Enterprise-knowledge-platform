from datetime import datetime, timezone
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, Field, field_validator


class SensitivitySuggestion(StrEnum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"
    UNKNOWN = "unknown"


class EnrichmentStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED_LOW_QUALITY = "skipped_low_quality"


class NamedEntityItem(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    entity_type: str = Field(min_length=1, max_length=60)
    evidence: str | None = Field(default=None, max_length=300)


class ImportantDateItem(BaseModel):
    label: str = Field(min_length=1, max_length=120)
    date_value: str = Field(min_length=1, max_length=64)
    evidence: str | None = Field(default=None, max_length=300)


class EvidenceReference(BaseModel):
    field: str = Field(min_length=1, max_length=80)
    excerpt: str = Field(min_length=1, max_length=400)
    location: str | None = Field(default=None, max_length=80)


class ConfidenceScores(BaseModel):
    overall: float = Field(ge=0.0, le=1.0)
    title: float | None = Field(default=None, ge=0.0, le=1.0)
    summary: float | None = Field(default=None, ge=0.0, le=1.0)
    classification: float | None = Field(default=None, ge=0.0, le=1.0)
    entities: float | None = Field(default=None, ge=0.0, le=1.0)
    sensitivity: float | None = Field(default=None, ge=0.0, le=1.0)


def _clean_string_list(values: list[str], max_item_len: int) -> list[str]:
    seen: set[str] = set()
    cleaned: list[str] = []
    for raw in values:
        item = raw.strip()
        if not item:
            continue
        if len(item) > max_item_len:
            item = item[:max_item_len]
        key = item.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(item)
    return cleaned


class AIMetadataOutput(BaseModel):
    """
    Strictly validated AI-generated metadata suggestions.
    Never includes approval status, ownership, or access-control enforcement fields.
    """

    title: str | None = Field(default=None, max_length=300)
    short_summary: str | None = Field(default=None, max_length=500)
    detailed_summary: str | None = Field(default=None, max_length=4000)
    document_type: str | None = Field(default=None, max_length=120)
    primary_category: str | None = Field(default=None, max_length=120)
    subcategories: list[str] = Field(default_factory=list, max_length=10)
    keywords: list[str] = Field(default_factory=list, max_length=25)
    topics: list[str] = Field(default_factory=list, max_length=15)
    department_suggestion: str | None = Field(default=None, max_length=120)
    language: str | None = Field(default=None, max_length=64)
    named_entities: list[NamedEntityItem] = Field(default_factory=list, max_length=50)
    important_dates: list[ImportantDateItem] = Field(default_factory=list, max_length=30)
    sensitivity_suggestion: SensitivitySuggestion = SensitivitySuggestion.UNKNOWN
    confidence_scores: ConfidenceScores
    evidence: list[EvidenceReference] = Field(default_factory=list, max_length=25)
    insufficient_evidence_fields: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("subcategories", "topics", mode="before")
    @classmethod
    def _normalize_short_lists(cls, value: list[str] | None) -> list[str]:
        if value is None:
            return []
        return _clean_string_list(value, max_item_len=100)

    @field_validator("keywords", mode="before")
    @classmethod
    def _normalize_keywords(cls, value: list[str] | None) -> list[str]:
        if value is None:
            return []
        return _clean_string_list(value, max_item_len=80)


class LLMTokenUsage(BaseModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)


class LLMGenerationResult(BaseModel):
    provider: str
    model: str
    parsed_metadata: AIMetadataOutput
    token_usage: LLMTokenUsage = Field(default_factory=LLMTokenUsage)
    latency_ms: int = Field(ge=0)


class ExtractionQualityAssessment(BaseModel):
    text_found: bool
    total_characters: int = Field(ge=0)
    quality_percentage: float | None = Field(default=None, ge=0.0, le=100.0)
    is_sufficient_for_ai: bool
    reason: str | None = None


class DocumentEnrichmentRecord(BaseModel):
    """Persisted AI metadata enrichment record linked to a document version."""

    id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    document_version_id: UUID
    processing_job_id: UUID | None = None
    status: EnrichmentStatus = EnrichmentStatus.PENDING
    provider: str
    model: str
    extraction_quality_percentage: float | None = Field(default=None, ge=0.0, le=100.0)
    metadata: AIMetadataOutput | None = None
    token_usage: LLMTokenUsage | None = None
    error_message: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class EnrichmentTriggerResponse(BaseModel):
    document_id: UUID
    document_version_id: UUID
    enrichment_id: UUID
    status: EnrichmentStatus
    provider: str
    model: str
    low_confidence_warning: bool = False
    message: str


class EnrichmentStatusResponse(BaseModel):
    document_id: UUID
    document_version_id: UUID
    enrichment_id: UUID
    status: EnrichmentStatus
    provider: str
    model: str
    extraction_quality_percentage: float | None = None
    error_message: str | None = None
    updated_at: datetime


class EnrichmentMetadataResponse(BaseModel):
    document_id: UUID
    document_version_id: UUID
    enrichment_id: UUID
    status: EnrichmentStatus
    provider: str
    model: str
    extraction_quality_percentage: float | None = None
    low_confidence_warning: bool = False
    metadata: AIMetadataOutput | None = None
    token_usage: LLMTokenUsage | None = None
    created_at: datetime
    updated_at: datetime
