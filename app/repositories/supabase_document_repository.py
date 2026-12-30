from contextlib import AbstractContextManager, nullcontext
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from postgrest.exceptions import APIError
from supabase import Client

from app.schemas.persistence import (
    AuditLogRecord,
    DocumentRecord,
    DocumentVersionRecord,
    DuplicateDetectionRecord,
    ProcessingJobRecord,
    ProcessingStatus,
    ReviewStatus,
    SupportedFileFormat,
)
from app.services.document_lifecycle_service import (
    ConcurrentJobClaimError,
    DuplicateDocumentError,
    InvalidReviewTransitionError,
    UniqueChecksumViolationError,
)


def _is_unique_violation(error: APIError) -> bool:
    code = getattr(error, "code", None)
    if code == "23505":
        return True
    message = str(error)
    return "23505" in message or "duplicate key" in message.lower()


class SupabaseDocumentRepository:
    """Supabase PostgreSQL adapter implementing `DocumentRepository` and atomic RPC calls."""

    def __init__(self, client: Client):
        self._client = client

    def transaction(self) -> AbstractContextManager[None]:
        """PostgREST single-request boundary; multi-table writes use atomic RPC methods."""
        return nullcontext()

    # --- Atomic multi-table RPC operations ---

    def register_new_document_atomic(
        self,
        *,
        original_filename: str,
        stored_filename: str,
        storage_bucket: str,
        storage_path: str,
        file_format: SupportedFileFormat | str,
        mime_type: str | None,
        size_bytes: int,
        sha256_checksum: str,
        department: str | None = None,
        uploader_id: UUID | None = None,
        uploader_email: str | None = None,
    ) -> tuple[DocumentRecord, DocumentVersionRecord, ProcessingJobRecord]:
        fmt = SupportedFileFormat(file_format).value
        payload: dict[str, Any] = {
            "p_original_filename": original_filename,
            "p_stored_filename": stored_filename,
            "p_storage_bucket": storage_bucket,
            "p_storage_path": storage_path,
            "p_file_format": fmt,
            "p_mime_type": mime_type,
            "p_size_bytes": size_bytes,
            "p_sha256_checksum": sha256_checksum.strip().lower(),
            "p_department": department,
            "p_uploader_id": str(uploader_id) if uploader_id else None,
            "p_uploader_email": uploader_email,
        }
        response = self._client.rpc("register_new_document_atomic", payload).execute()
        data = response.data
        if not isinstance(data, dict):
            raise RuntimeError("Unexpected RPC response from register_new_document_atomic")

        if data.get("status") == "duplicate":
            existing = DocumentVersionRecord.model_validate(data["existing_version"])
            raise DuplicateDocumentError(existing)

        return (
            DocumentRecord.model_validate(data["document"]),
            DocumentVersionRecord.model_validate(data["version"]),
            ProcessingJobRecord.model_validate(data["job"]),
        )

    def register_new_version_atomic(
        self,
        *,
        document_id: UUID,
        original_filename: str,
        stored_filename: str,
        storage_bucket: str,
        storage_path: str,
        file_format: SupportedFileFormat | str,
        mime_type: str | None,
        size_bytes: int,
        sha256_checksum: str,
        uploader_id: UUID | None = None,
        uploader_email: str | None = None,
    ) -> tuple[DocumentRecord, DocumentVersionRecord, ProcessingJobRecord]:
        fmt = SupportedFileFormat(file_format).value
        payload: dict[str, Any] = {
            "p_document_id": str(document_id),
            "p_original_filename": original_filename,
            "p_stored_filename": stored_filename,
            "p_storage_bucket": storage_bucket,
            "p_storage_path": storage_path,
            "p_file_format": fmt,
            "p_mime_type": mime_type,
            "p_size_bytes": size_bytes,
            "p_sha256_checksum": sha256_checksum.strip().lower(),
            "p_uploader_id": str(uploader_id) if uploader_id else None,
            "p_uploader_email": uploader_email,
        }
        response = self._client.rpc("register_new_version_atomic", payload).execute()
        data = response.data
        if not isinstance(data, dict):
            raise RuntimeError("Unexpected RPC response from register_new_version_atomic")

        status = data.get("status")
        if status == "not_found":
            raise LookupError(f"Document not found: {document_id}")
        if status == "duplicate":
            existing = DocumentVersionRecord.model_validate(data["existing_version"])
            raise DuplicateDocumentError(existing)

        return (
            DocumentRecord.model_validate(data["document"]),
            DocumentVersionRecord.model_validate(data["version"]),
            ProcessingJobRecord.model_validate(data["job"]),
        )

    def transition_processing_job_atomic(
        self,
        job_id: UUID,
        *,
        expected_status: ProcessingStatus,
        target_status: ProcessingStatus,
        increment_attempt: bool = False,
        started_at: datetime | None = None,
        completed_at: datetime | None = None,
        error_message: str | None = None,
    ) -> ProcessingJobRecord:
        payload: dict[str, Any] = {
            "p_job_id": str(job_id),
            "p_expected_status": expected_status.value,
            "p_target_status": target_status.value,
            "p_increment_attempt": increment_attempt,
            "p_started_at": started_at.isoformat() if started_at else None,
            "p_completed_at": completed_at.isoformat() if completed_at else None,
            "p_error_message": error_message,
        }
        response = self._client.rpc("transition_processing_job_atomic", payload).execute()
        data = response.data
        if not isinstance(data, dict):
            raise RuntimeError("Unexpected RPC response from transition_processing_job_atomic")

        status = data.get("status")
        if status == "not_found":
            raise LookupError(f"Processing job not found: {job_id}")
        if status == "conflict":
            raise ConcurrentJobClaimError(
                f"Processing job {job_id} was concurrently modified from {expected_status.value}"
            )
        return ProcessingJobRecord.model_validate(data["job"])

    def transition_review_status_atomic(
        self,
        document_id: UUID,
        *,
        target_status: ReviewStatus,
        reviewer_id: UUID | None = None,
        reviewer_email: str | None = None,
        review_notes: str | None = None,
    ) -> DocumentRecord:
        payload: dict[str, Any] = {
            "p_document_id": str(document_id),
            "p_target_status": target_status.value,
            "p_reviewer_id": str(reviewer_id) if reviewer_id else None,
            "p_reviewer_email": reviewer_email,
            "p_review_notes": review_notes,
        }
        response = self._client.rpc("transition_review_status_atomic", payload).execute()
        data = response.data
        if not isinstance(data, dict):
            raise RuntimeError("Unexpected RPC response from transition_review_status_atomic")

        status = data.get("status")
        if status == "not_found":
            raise LookupError(f"Document not found: {document_id}")
        if status == "invalid_transition":
            raise InvalidReviewTransitionError(
                f"Invalid review transition from {data.get('current_status')} to {target_status.value}"
            )
        return DocumentRecord.model_validate(data["document"])

    # --- DocumentRepository protocol methods ---

    def create_document(self, document: DocumentRecord) -> DocumentRecord:
        res = (
            self._client.table("documents")
            .insert(document.model_dump(mode="json"))
            .execute()
        )
        return DocumentRecord.model_validate(res.data[0])

    def get_document(self, document_id: UUID) -> DocumentRecord | None:
        res = (
            self._client.table("documents")
            .select("*")
            .eq("id", str(document_id))
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return DocumentRecord.model_validate(res.data[0])

    def list_documents(self, limit: int = 100) -> list[DocumentRecord]:
        res = (
            self._client.table("documents")
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [DocumentRecord.model_validate(row) for row in res.data]

    def list_approved_documents(self) -> list[DocumentRecord]:
        res = (
            self._client.table("documents")
            .select("*")
            .eq("review_status", ReviewStatus.APPROVED.value)
            .order("created_at", desc=True)
            .execute()
        )
        return [DocumentRecord.model_validate(row) for row in res.data]

    def set_current_version(self, document_id: UUID, version_id: UUID) -> DocumentRecord:
        res = (
            self._client.table("documents")
            .update({"current_version_id": str(version_id)})
            .eq("id", str(document_id))
            .execute()
        )
        return DocumentRecord.model_validate(res.data[0])

    def update_review_status(
        self,
        document_id: UUID,
        review_status: ReviewStatus,
        reviewed_by: UUID | None = None,
        review_notes: str | None = None,
    ) -> DocumentRecord:
        payload: dict[str, Any] = {
            "review_status": review_status.value,
            "reviewed_by": str(reviewed_by) if reviewed_by else None,
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
            "review_notes": review_notes,
        }
        res = (
            self._client.table("documents")
            .update(payload)
            .eq("id", str(document_id))
            .execute()
        )
        return DocumentRecord.model_validate(res.data[0])

    def create_version(self, version: DocumentVersionRecord) -> DocumentVersionRecord:
        try:
            res = (
                self._client.table("document_versions")
                .insert(version.model_dump(mode="json"))
                .execute()
            )
            return DocumentVersionRecord.model_validate(res.data[0])
        except APIError as error:
            if _is_unique_violation(error):
                raise UniqueChecksumViolationError(str(error)) from error
            raise

    def get_version(self, version_id: UUID) -> DocumentVersionRecord | None:
        res = (
            self._client.table("document_versions")
            .select("*")
            .eq("id", str(version_id))
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return DocumentVersionRecord.model_validate(res.data[0])

    def get_current_version(self, document_id: UUID) -> DocumentVersionRecord | None:
        res = (
            self._client.table("document_versions")
            .select("*")
            .eq("document_id", str(document_id))
            .eq("is_current", True)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return DocumentVersionRecord.model_validate(res.data[0])

    def list_versions(self, document_id: UUID) -> list[DocumentVersionRecord]:
        res = (
            self._client.table("document_versions")
            .select("*")
            .eq("document_id", str(document_id))
            .order("version_number", desc=False)
            .execute()
        )
        return [DocumentVersionRecord.model_validate(row) for row in res.data]

    def mark_version_superseded(self, version_id: UUID) -> None:
        (
            self._client.table("document_versions")
            .update({"is_current": False})
            .eq("id", str(version_id))
            .execute()
        )

    def find_version_by_checksum(self, sha256_checksum: str) -> DocumentVersionRecord | None:
        res = (
            self._client.table("document_versions")
            .select("*")
            .eq("sha256_checksum", sha256_checksum.strip().lower())
            .eq("is_current", True)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return DocumentVersionRecord.model_validate(res.data[0])

    def create_processing_job(self, job: ProcessingJobRecord) -> ProcessingJobRecord:
        res = (
            self._client.table("processing_jobs")
            .insert(job.model_dump(mode="json"))
            .execute()
        )
        return ProcessingJobRecord.model_validate(res.data[0])

    def get_processing_job(self, job_id: UUID) -> ProcessingJobRecord | None:
        res = (
            self._client.table("processing_jobs")
            .select("*")
            .eq("id", str(job_id))
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return ProcessingJobRecord.model_validate(res.data[0])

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
    ) -> ProcessingJobRecord | None:
        payload: dict[str, Any] = {
            "status": status.value,
            "error_message": error_message,
        }
        if started_at is not None:
            payload["started_at"] = started_at.isoformat()
        if completed_at is not None:
            payload["completed_at"] = completed_at.isoformat()
        if increment_attempt:
            current = self.get_processing_job(job_id)
            if current is None or current.status != expected_status:
                return None
            payload["attempt_count"] = current.attempt_count + 1

        res = (
            self._client.table("processing_jobs")
            .update(payload)
            .eq("id", str(job_id))
            .eq("status", expected_status.value)
            .execute()
        )
        if not res.data:
            return None
        return ProcessingJobRecord.model_validate(res.data[0])

    def record_duplicate_detection(
        self, detection: DuplicateDetectionRecord
    ) -> DuplicateDetectionRecord:
        res = (
            self._client.table("duplicate_detections")
            .insert(detection.model_dump(mode="json"))
            .execute()
        )
        return DuplicateDetectionRecord.model_validate(res.data[0])

    def append_audit_log(self, entry: AuditLogRecord) -> AuditLogRecord:
        res = (
            self._client.table("document_audit_logs")
            .insert(entry.model_dump(mode="json"))
            .execute()
        )
        return AuditLogRecord.model_validate(res.data[0])

    def list_audit_logs(self, document_id: UUID) -> list[AuditLogRecord]:
        res = (
            self._client.table("document_audit_logs")
            .select("*")
            .eq("document_id", str(document_id))
            .order("created_at", desc=True)
            .execute()
        )
        return [AuditLogRecord.model_validate(row) for row in res.data]

    def list_recent_audit_logs(self, limit: int = 100) -> list[AuditLogRecord]:
        res = (
            self._client.table("document_audit_logs")
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return [AuditLogRecord.model_validate(row) for row in res.data]
