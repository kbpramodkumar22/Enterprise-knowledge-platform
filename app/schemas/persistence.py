from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID, uuid4

from pydantic import BaseModel, BeforeValidator, Field, StringConstraints


def _normalize_sha256(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip().lower()
    return value


Sha256Hex = Annotated[
    str,
    BeforeValidator(_normalize_sha256),
    StringConstraints(pattern=r"^[a-f0-9]{64}$", min_length=64, max_length=64),
]


class SupportedFileFormat(StrEnum):
    PDF = "PDF"
    DOCX = "DOCX"
    XLSX = "XLSX"
    PPTX = "PPTX"


class ProcessingStatus(StrEnum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class ReviewStatus(StrEnum):
    PENDING_REVIEW = "pending_review"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class DuplicateResolution(StrEnum):
    REJECTED = "rejected"
    LINKED_EXISTING = "linked_existing"
    NEW_VERSION = "new_version"


class AuditAction(StrEnum):
    DOCUMENT_CREATED = "document_created"
    VERSION_UPLOADED = "version_uploaded"
    VERSION_SUPERSEDED = "version_superseded"
    PROCESSING_QUEUED = "processing_queued"
    PROCESSING_STARTED = "processing_started"
    PROCESSING_COMPLETED = "processing_completed"
    PROCESSING_FAILED = "processing_failed"
    DUPLICATE_DETECTED = "duplicate_detected"
    REVIEW_UPDATED = "review_updated"
    OWNERSHIP_UPDATED = "ownership_updated"


class DocumentRecord(BaseModel):
    """Logical document entity persisted in PostgreSQL `documents` table."""

    id: UUID = Field(default_factory=uuid4)
    current_version_id: UUID | None = None

    title: str | None = None
    document_type: str | None = None
    subject: str | None = None
    summary: str | None = None
    keywords: list[str] = Field(default_factory=list)
    language: str | None = None

    department: str | None = None
    document_owner_id: UUID | None = None
    document_owner_name: str | None = None
    uploader_id: UUID | None = None
    uploader_email: str | None = None

    review_status: ReviewStatus = ReviewStatus.PENDING_REVIEW
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DocumentVersionRecord(BaseModel):
    """Immutable version record persisted in PostgreSQL `document_versions` table."""

    id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    version_number: int = Field(ge=1)
    supersedes_version_id: UUID | None = None
    is_current: bool = True

    original_filename: str
    stored_filename: str
    storage_bucket: str = "documents"
    storage_path: str
    file_format: SupportedFileFormat
    mime_type: str | None = None
    size_bytes: int = Field(ge=0)
    page_count: int | None = Field(default=None, ge=0)
    sha256_checksum: Sha256Hex

    uploaded_by: UUID | None = None
    uploader_email: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ProcessingJobRecord(BaseModel):
    """Extraction/ingestion job record persisted in PostgreSQL `processing_jobs` table."""

    id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    document_version_id: UUID
    job_type: str = "text_extraction"
    status: ProcessingStatus = ProcessingStatus.UPLOADED
    attempt_count: int = Field(default=0, ge=0)
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DuplicateDetectionRecord(BaseModel):
    """Audit record for SHA-256 duplicate matches."""

    id: UUID = Field(default_factory=uuid4)
    sha256_checksum: Sha256Hex
    existing_document_id: UUID
    existing_version_id: UUID
    attempted_filename: str
    attempted_by: UUID | None = None
    resolution: DuplicateResolution = DuplicateResolution.REJECTED
    detected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AuditLogRecord(BaseModel):
    """Immutable audit log entry persisted in PostgreSQL `document_audit_logs` table."""

    id: UUID = Field(default_factory=uuid4)
    document_id: UUID
    document_version_id: UUID | None = None
    actor_id: UUID | None = None
    actor_email: str | None = None
    action: AuditAction
    previous_state: dict[str, Any] | None = None
    new_state: dict[str, Any] | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
