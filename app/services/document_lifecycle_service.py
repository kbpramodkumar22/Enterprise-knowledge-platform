from datetime import datetime, timezone
from uuid import UUID

from app.repositories.base import DocumentRepository, validate_storage_path
from app.schemas.persistence import (
    AuditAction,
    AuditLogRecord,
    DocumentRecord,
    DocumentVersionRecord,
    DuplicateDetectionRecord,
    DuplicateResolution,
    ProcessingJobRecord,
    ProcessingStatus,
    ReviewStatus,
    SupportedFileFormat,
)


class DuplicateDocumentError(Exception):
    """Raised when an uploaded file matches an existing SHA-256 checksum."""

    def __init__(self, existing_version: DocumentVersionRecord):
        self.existing_version = existing_version
        super().__init__(
            f"Duplicate content detected (checksum={existing_version.sha256_checksum}, "
            f"document_id={existing_version.document_id}, version={existing_version.version_number})"
        )


class UniqueChecksumViolationError(Exception):
    """Raised by repository adapters when PostgreSQL rejects a concurrent duplicate checksum."""


class ConcurrentJobClaimError(Exception):
    """Raised when a processing job status transition loses an optimistic-locking race."""


class InvalidLifecycleTransitionError(ValueError):
    """Raised when a processing status transition violates the lifecycle state machine."""


class InvalidReviewTransitionError(InvalidLifecycleTransitionError):
    """Raised when a review status transition violates the review state machine."""


class UnauthorizedReviewActionError(PermissionError):
    """Raised when a reviewer lacks authority or attempts self-approval/self-rejection."""


ALLOWED_PROCESSING_TRANSITIONS: dict[ProcessingStatus, frozenset[ProcessingStatus]] = {
    ProcessingStatus.UPLOADED: frozenset({ProcessingStatus.QUEUED, ProcessingStatus.FAILED}),
    ProcessingStatus.QUEUED: frozenset({ProcessingStatus.PROCESSING, ProcessingStatus.FAILED}),
    ProcessingStatus.PROCESSING: frozenset({ProcessingStatus.COMPLETED, ProcessingStatus.FAILED}),
    ProcessingStatus.COMPLETED: frozenset(),
    ProcessingStatus.FAILED: frozenset({ProcessingStatus.QUEUED}),
}

PROCESSING_AUDIT_ACTIONS: dict[ProcessingStatus, AuditAction] = {
    ProcessingStatus.QUEUED: AuditAction.PROCESSING_QUEUED,
    ProcessingStatus.PROCESSING: AuditAction.PROCESSING_STARTED,
    ProcessingStatus.COMPLETED: AuditAction.PROCESSING_COMPLETED,
    ProcessingStatus.FAILED: AuditAction.PROCESSING_FAILED,
}


def validate_processing_transition(
    current: ProcessingStatus, target: ProcessingStatus
) -> None:
    """Validate that transitioning from `current` to `target` is permitted."""
    allowed = ALLOWED_PROCESSING_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidLifecycleTransitionError(
            f"Invalid processing transition: {current.value} -> {target.value}"
        )


ALLOWED_REVIEW_TRANSITIONS: dict[ReviewStatus, frozenset[ReviewStatus]] = {
    ReviewStatus.PENDING_REVIEW: frozenset({ReviewStatus.IN_REVIEW}),
    ReviewStatus.IN_REVIEW: frozenset({ReviewStatus.APPROVED, ReviewStatus.REJECTED}),
    ReviewStatus.REJECTED: frozenset({ReviewStatus.IN_REVIEW}),
    ReviewStatus.APPROVED: frozenset({ReviewStatus.ARCHIVED}),
    ReviewStatus.ARCHIVED: frozenset(),
}


def validate_review_transition(current: ReviewStatus, target: ReviewStatus) -> None:
    """Validate that transitioning review status from `current` to `target` is permitted."""
    allowed = ALLOWED_REVIEW_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidReviewTransitionError(
            f"Invalid review transition: {current.value} -> {target.value}"
        )


def is_approved_knowledge(document: DocumentRecord) -> bool:
    """Return True only when a document has been explicitly approved."""
    return document.review_status == ReviewStatus.APPROVED


def authorize_review_decision(
    document: DocumentRecord,
    target_status: ReviewStatus,
    reviewer_id: UUID | None,
    review_notes: str | None,
) -> None:
    """Enforce reviewer identity, separation of duties, and rejection comment rules."""
    if target_status in {ReviewStatus.APPROVED, ReviewStatus.REJECTED}:
        if reviewer_id is None:
            raise UnauthorizedReviewActionError(
                "Reviewer identity is required for approval or rejection"
            )
        if document.uploader_id is None and document.document_owner_id is None:
            raise UnauthorizedReviewActionError(
                "Document lacks uploader/owner attribution for separation-of-duties verification"
            )
        if reviewer_id in {document.uploader_id, document.document_owner_id}:
            raise UnauthorizedReviewActionError(
                "Uploader or document owner cannot approve or reject their own document"
            )

    if target_status == ReviewStatus.REJECTED and not (review_notes and review_notes.strip()):
        raise ValueError("Rejection requires non-empty review_notes")


class DocumentLifecycleService:
    """Coordinates atomic document registration, versioning, duplicate checks, and audit logging."""

    def __init__(self, repository: DocumentRepository):
        self.repository = repository

    def _record_and_raise_duplicate(
        self,
        existing: DocumentVersionRecord,
        *,
        sha256_checksum: str,
        original_filename: str,
        uploader_id: UUID | None,
        uploader_email: str | None,
    ) -> None:
        self.repository.record_duplicate_detection(
            DuplicateDetectionRecord(
                sha256_checksum=sha256_checksum,
                existing_document_id=existing.document_id,
                existing_version_id=existing.id,
                attempted_filename=original_filename,
                attempted_by=uploader_id,
                resolution=DuplicateResolution.REJECTED,
            )
        )
        self.repository.append_audit_log(
            AuditLogRecord(
                document_id=existing.document_id,
                document_version_id=existing.id,
                actor_id=uploader_id,
                actor_email=uploader_email,
                action=AuditAction.DUPLICATE_DETECTED,
                metadata={"attempted_filename": original_filename, "sha256": sha256_checksum},
            )
        )
        raise DuplicateDocumentError(existing)

    def register_new_document(
        self,
        *,
        original_filename: str,
        stored_filename: str,
        storage_path: str,
        file_format: SupportedFileFormat | str,
        size_bytes: int,
        sha256_checksum: str,
        storage_bucket: str = "documents",
        mime_type: str | None = None,
        department: str | None = None,
        uploader_id: UUID | None = None,
        uploader_email: str | None = None,
    ) -> tuple[DocumentRecord, DocumentVersionRecord, ProcessingJobRecord]:
        """Atomically register a new document, its v1 version, processing job, and audit entry."""
        safe_path = validate_storage_path(storage_path)
        normalized_checksum = sha256_checksum.strip().lower()

        with self.repository.transaction():
            existing = self.repository.find_version_by_checksum(normalized_checksum)
            if existing is not None:
                self._record_and_raise_duplicate(
                    existing,
                    sha256_checksum=normalized_checksum,
                    original_filename=original_filename,
                    uploader_id=uploader_id,
                    uploader_email=uploader_email,
                )

            document = self.repository.create_document(
                DocumentRecord(
                    department=department,
                    uploader_id=uploader_id,
                    uploader_email=uploader_email,
                    document_owner_id=uploader_id,
                )
            )
            try:
                version = self.repository.create_version(
                    DocumentVersionRecord(
                        document_id=document.id,
                        version_number=1,
                        original_filename=original_filename,
                        stored_filename=stored_filename,
                        storage_bucket=storage_bucket,
                        storage_path=safe_path,
                        file_format=file_format,
                        mime_type=mime_type,
                        size_bytes=size_bytes,
                        sha256_checksum=normalized_checksum,
                        uploaded_by=uploader_id,
                        uploader_email=uploader_email,
                    )
                )
            except UniqueChecksumViolationError as exc:
                concurrent_existing = self.repository.find_version_by_checksum(normalized_checksum)
                if concurrent_existing is not None:
                    self._record_and_raise_duplicate(
                        concurrent_existing,
                        sha256_checksum=normalized_checksum,
                        original_filename=original_filename,
                        uploader_id=uploader_id,
                        uploader_email=uploader_email,
                    )
                raise exc

            document = self.repository.set_current_version(document.id, version.id)
            job = self.repository.create_processing_job(
                ProcessingJobRecord(
                    document_id=document.id,
                    document_version_id=version.id,
                    status=ProcessingStatus.UPLOADED,
                )
            )
            self.repository.append_audit_log(
                AuditLogRecord(
                    document_id=document.id,
                    document_version_id=version.id,
                    actor_id=uploader_id,
                    actor_email=uploader_email,
                    action=AuditAction.DOCUMENT_CREATED,
                    new_state={"version_number": 1, "review_status": document.review_status.value},
                )
            )
            return document, version, job

    def register_new_version(
        self,
        *,
        document_id: UUID,
        original_filename: str,
        stored_filename: str,
        storage_path: str,
        file_format: SupportedFileFormat | str,
        size_bytes: int,
        sha256_checksum: str,
        storage_bucket: str = "documents",
        mime_type: str | None = None,
        uploader_id: UUID | None = None,
        uploader_email: str | None = None,
    ) -> tuple[DocumentRecord, DocumentVersionRecord, ProcessingJobRecord]:
        """Atomically supersede the current version of an existing document with a new version."""
        safe_path = validate_storage_path(storage_path)
        normalized_checksum = sha256_checksum.strip().lower()

        with self.repository.transaction():
            document = self.repository.get_document(document_id)
            if document is None:
                raise LookupError(f"Document not found: {document_id}")

            existing_dup = self.repository.find_version_by_checksum(normalized_checksum)
            if existing_dup is not None:
                self._record_and_raise_duplicate(
                    existing_dup,
                    sha256_checksum=normalized_checksum,
                    original_filename=original_filename,
                    uploader_id=uploader_id,
                    uploader_email=uploader_email,
                )

            current_version = self.repository.get_current_version(document_id)
            next_version_number = (
                current_version.version_number + 1 if current_version is not None else 1
            )
            supersedes_id = current_version.id if current_version is not None else None

            if current_version is not None:
                self.repository.mark_version_superseded(current_version.id)
                self.repository.append_audit_log(
                    AuditLogRecord(
                        document_id=document_id,
                        document_version_id=current_version.id,
                        actor_id=uploader_id,
                        actor_email=uploader_email,
                        action=AuditAction.VERSION_SUPERSEDED,
                        previous_state={"is_current": True, "version_number": current_version.version_number},
                        new_state={"is_current": False, "superseded_by_version": next_version_number},
                    )
                )

            new_version = self.repository.create_version(
                DocumentVersionRecord(
                    document_id=document_id,
                    version_number=next_version_number,
                    supersedes_version_id=supersedes_id,
                    is_current=True,
                    original_filename=original_filename,
                    stored_filename=stored_filename,
                    storage_bucket=storage_bucket,
                    storage_path=safe_path,
                    file_format=file_format,
                    mime_type=mime_type,
                    size_bytes=size_bytes,
                    sha256_checksum=normalized_checksum,
                    uploaded_by=uploader_id,
                    uploader_email=uploader_email,
                )
            )
            updated_doc = self.repository.set_current_version(document_id, new_version.id)
            job = self.repository.create_processing_job(
                ProcessingJobRecord(
                    document_id=document_id,
                    document_version_id=new_version.id,
                    status=ProcessingStatus.UPLOADED,
                )
            )
            self.repository.append_audit_log(
                AuditLogRecord(
                    document_id=document_id,
                    document_version_id=new_version.id,
                    actor_id=uploader_id,
                    actor_email=uploader_email,
                    action=AuditAction.VERSION_UPLOADED,
                    new_state={"version_number": next_version_number},
                )
            )
            return updated_doc, new_version, job

    def transition_processing_status(
        self,
        job_id: UUID,
        target_status: ProcessingStatus,
        error_message: str | None = None,
    ) -> ProcessingJobRecord:
        """Atomically transition a processing job with optimistic locking and audit logging."""
        with self.repository.transaction():
            job = self.repository.get_processing_job(job_id)
            if job is None:
                raise LookupError(f"Processing job not found: {job_id}")

            validate_processing_transition(job.status, target_status)

            now = datetime.now(timezone.utc)
            increment_attempt = target_status == ProcessingStatus.PROCESSING
            started_at = now if target_status == ProcessingStatus.PROCESSING else None
            completed_at = (
                now
                if target_status in {ProcessingStatus.COMPLETED, ProcessingStatus.FAILED}
                else None
            )

            updated_job = self.repository.update_processing_job_status(
                job_id=job_id,
                expected_status=job.status,
                status=target_status,
                increment_attempt=increment_attempt,
                started_at=started_at,
                completed_at=completed_at,
                error_message=error_message,
            )
            if updated_job is None:
                raise ConcurrentJobClaimError(
                    f"Processing job {job_id} was concurrently modified from {job.status.value}"
                )

            audit_action = PROCESSING_AUDIT_ACTIONS.get(target_status)
            if audit_action is not None:
                self.repository.append_audit_log(
                    AuditLogRecord(
                        document_id=job.document_id,
                        document_version_id=job.document_version_id,
                        action=audit_action,
                        previous_state={"status": job.status.value, "attempt_count": job.attempt_count},
                        new_state={
                            "status": updated_job.status.value,
                            "attempt_count": updated_job.attempt_count,
                        },
                        metadata={"error_message": error_message} if error_message else {},
                    )
                )

            return updated_job

    def submit_for_review(
        self,
        document_id: UUID,
        *,
        submitted_by: UUID | None = None,
        notes: str | None = None,
    ) -> DocumentRecord:
        """Submit a pending or rejected document for review."""
        return self.update_review_status(
            document_id=document_id,
            target_status=ReviewStatus.IN_REVIEW,
            reviewed_by=submitted_by,
            review_notes=notes,
        )

    def approve_document(
        self,
        document_id: UUID,
        *,
        reviewer_id: UUID | None,
        review_notes: str | None = None,
    ) -> DocumentRecord:
        """Approve a document currently in review."""
        return self.update_review_status(
            document_id=document_id,
            target_status=ReviewStatus.APPROVED,
            reviewed_by=reviewer_id,
            review_notes=review_notes,
        )

    def reject_document(
        self,
        document_id: UUID,
        *,
        reviewer_id: UUID | None,
        review_notes: str | None,
    ) -> DocumentRecord:
        """Reject a document currently in review with required review comments."""
        return self.update_review_status(
            document_id=document_id,
            target_status=ReviewStatus.REJECTED,
            reviewed_by=reviewer_id,
            review_notes=review_notes,
        )

    def update_review_status(
        self,
        document_id: UUID,
        target_status: ReviewStatus,
        reviewed_by: UUID | None = None,
        review_notes: str | None = None,
    ) -> DocumentRecord:
        """Atomically validate and update document review status with audit logging."""
        with self.repository.transaction():
            document = self.repository.get_document(document_id)
            if document is None:
                raise LookupError(f"Document not found: {document_id}")

            validate_review_transition(document.review_status, target_status)
            authorize_review_decision(document, target_status, reviewed_by, review_notes)

            previous = document.review_status.value
            updated = self.repository.update_review_status(
                document_id=document_id,
                review_status=target_status,
                reviewed_by=reviewed_by,
                review_notes=review_notes,
            )
            self.repository.append_audit_log(
                AuditLogRecord(
                    document_id=document_id,
                    document_version_id=document.current_version_id,
                    actor_id=reviewed_by,
                    action=AuditAction.REVIEW_UPDATED,
                    previous_state={"review_status": previous},
                    new_state={"review_status": target_status.value},
                    metadata={"review_notes": review_notes} if review_notes else {},
                )
            )
            return updated
