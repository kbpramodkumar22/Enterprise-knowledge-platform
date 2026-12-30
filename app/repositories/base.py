from contextlib import AbstractContextManager
from datetime import datetime
from pathlib import PurePosixPath
from typing import Protocol, runtime_checkable
from uuid import UUID

from app.schemas.persistence import (
    AuditLogRecord,
    DocumentRecord,
    DocumentVersionRecord,
    DuplicateDetectionRecord,
    ProcessingJobRecord,
    ProcessingStatus,
    ReviewStatus,
)


def validate_storage_path(storage_path: str) -> str:
    """Validate that a Supabase Storage object path is relative and free of traversal."""
    normalized = storage_path.strip()
    if not normalized or "\\" in normalized or normalized.startswith("/"):
        raise ValueError(f"Unsafe storage path: {storage_path!r}")

    posix_path = PurePosixPath(normalized)
    if posix_path.is_absolute() or ".." in posix_path.parts:
        raise ValueError(f"Path traversal detected in storage path: {storage_path!r}")

    return posix_path.as_posix()


@runtime_checkable
class DocumentRepository(Protocol):
    """Persistence contract for Supabase PostgreSQL document metadata and lifecycle state."""

    def transaction(self) -> AbstractContextManager[None]: ...

    def create_document(self, document: DocumentRecord) -> DocumentRecord: ...

    def get_document(self, document_id: UUID) -> DocumentRecord | None: ...

    def list_approved_documents(self) -> list[DocumentRecord]: ...

    def set_current_version(self, document_id: UUID, version_id: UUID) -> DocumentRecord: ...

    def update_review_status(
        self,
        document_id: UUID,
        review_status: ReviewStatus,
        reviewed_by: UUID | None = None,
        review_notes: str | None = None,
    ) -> DocumentRecord: ...

    def create_version(self, version: DocumentVersionRecord) -> DocumentVersionRecord: ...

    def get_version(self, version_id: UUID) -> DocumentVersionRecord | None: ...

    def get_current_version(self, document_id: UUID) -> DocumentVersionRecord | None: ...

    def list_versions(self, document_id: UUID) -> list[DocumentVersionRecord]: ...

    def mark_version_superseded(self, version_id: UUID) -> None: ...

    def find_version_by_checksum(self, sha256_checksum: str) -> DocumentVersionRecord | None: ...

    def create_processing_job(self, job: ProcessingJobRecord) -> ProcessingJobRecord: ...

    def get_processing_job(self, job_id: UUID) -> ProcessingJobRecord | None: ...

    def update_processing_job_status(
        self,
        job_id: UUID,
        *,
        expected_status: ProcessingStatus,
        status: ProcessingStatus,
        increment_attempt: bool = False,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        error_message: str | None = None,
    ) -> ProcessingJobRecord | None: ...

    def record_duplicate_detection(
        self, detection: DuplicateDetectionRecord
    ) -> DuplicateDetectionRecord: ...

    def append_audit_log(self, entry: AuditLogRecord) -> AuditLogRecord: ...

    def list_audit_logs(self, document_id: UUID) -> list[AuditLogRecord]: ...


@runtime_checkable
class StorageRepository(Protocol):
    """Object storage contract for Supabase Storage buckets."""

    def upload_object(
        self, bucket: str, path: str, data: bytes, content_type: str | None = None
    ) -> str: ...

    def download_object(self, bucket: str, path: str) -> bytes: ...

    def delete_object(self, bucket: str, path: str) -> None: ...

    def get_signed_url(self, bucket: str, path: str, expires_in_seconds: int = 3600) -> str: ...
