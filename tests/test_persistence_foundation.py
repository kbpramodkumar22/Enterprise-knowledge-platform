from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

from pydantic import ValidationError
import pytest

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
from app.services.checksum_service import compute_sha256_bytes, compute_sha256_file
from app.services.document_lifecycle_service import (
    ConcurrentJobClaimError,
    DocumentLifecycleService,
    DuplicateDocumentError,
    InvalidLifecycleTransitionError,
    UniqueChecksumViolationError,
    validate_processing_transition,
)


VALID_SHA256 = "a" * 64


def _make_mock_repo() -> MagicMock:
    repo = MagicMock(spec=DocumentRepository)
    repo.transaction.side_effect = lambda: nullcontext()
    return repo


# --- Schema & validation tests ---

def test_document_record_defaults():
    doc = DocumentRecord()
    assert doc.review_status == ReviewStatus.PENDING_REVIEW
    assert doc.keywords == []
    assert doc.current_version_id is None


def test_document_version_record_normalizes_sha256_and_validates_format():
    doc_id = uuid4()
    version = DocumentVersionRecord(
        document_id=doc_id,
        version_number=1,
        original_filename="guide.pdf",
        stored_filename="abc.pdf",
        storage_path=f"{doc_id}/v1/abc.pdf",
        file_format="PDF",
        size_bytes=1024,
        sha256_checksum=f"  {'A' * 64}  ",
    )
    assert version.is_current is True
    assert version.storage_bucket == "documents"
    assert version.file_format == SupportedFileFormat.PDF
    assert version.sha256_checksum == VALID_SHA256

    with pytest.raises(ValidationError):
        DocumentVersionRecord(
            document_id=doc_id,
            version_number=1,
            original_filename="guide.pdf",
            stored_filename="abc.pdf",
            storage_path="x/y.pdf",
            file_format="TXT",
            size_bytes=100,
            sha256_checksum=VALID_SHA256,
        )

    with pytest.raises(ValidationError):
        DocumentVersionRecord(
            document_id=doc_id,
            version_number=1,
            original_filename="guide.pdf",
            stored_filename="abc.pdf",
            storage_path="x/y.pdf",
            file_format="PDF",
            size_bytes=100,
            sha256_checksum="NOT_HEX",
        )

    with pytest.raises(ValidationError):
        DocumentVersionRecord(
            document_id=doc_id,
            version_number=0,
            original_filename="guide.pdf",
            stored_filename="abc.pdf",
            storage_path="x/y.pdf",
            file_format="PDF",
            size_bytes=100,
            sha256_checksum=VALID_SHA256,
        )


def test_processing_job_and_audit_schemas():
    doc_id = uuid4()
    ver_id = uuid4()
    job = ProcessingJobRecord(document_id=doc_id, document_version_id=ver_id)
    assert job.status == ProcessingStatus.UPLOADED
    assert job.attempt_count == 0

    dup = DuplicateDetectionRecord(
        sha256_checksum=VALID_SHA256,
        existing_document_id=doc_id,
        existing_version_id=ver_id,
        attempted_filename="copy.pdf",
    )
    assert dup.resolution == DuplicateResolution.REJECTED

    audit = AuditLogRecord(
        document_id=doc_id,
        document_version_id=ver_id,
        action=AuditAction.DOCUMENT_CREATED,
    )
    assert audit.metadata == {}


@pytest.mark.parametrize(
    "unsafe_path",
    ["", "   ", "/abs/path.pdf", "../secret.pdf", "docs/../../secret.pdf", "docs\\file.pdf"],
)
def test_validate_storage_path_rejects_unsafe_paths(unsafe_path):
    with pytest.raises(ValueError):
        validate_storage_path(unsafe_path)


def test_validate_storage_path_accepts_relative_posix_path():
    assert validate_storage_path("docs/123/v1/file.pdf") == "docs/123/v1/file.pdf"


# --- Checksum service tests ---

def test_compute_sha256_bytes_and_file(tmp_path):
    payload = b"enterprise-ai-knowledge-platform"
    expected = compute_sha256_bytes(payload)
    assert len(expected) == 64

    file_path = tmp_path / "sample.bin"
    file_path.write_bytes(payload)
    assert compute_sha256_file(file_path, chunk_size=8) == expected


def test_compute_sha256_file_missing_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        compute_sha256_file(tmp_path / "missing.bin")


# --- Lifecycle transition & mocked repository contract tests ---

@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ProcessingStatus.UPLOADED, ProcessingStatus.QUEUED),
        (ProcessingStatus.QUEUED, ProcessingStatus.PROCESSING),
        (ProcessingStatus.PROCESSING, ProcessingStatus.COMPLETED),
        (ProcessingStatus.PROCESSING, ProcessingStatus.FAILED),
        (ProcessingStatus.FAILED, ProcessingStatus.QUEUED),
    ],
)
def test_valid_processing_transitions(current, target):
    validate_processing_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ProcessingStatus.UPLOADED, ProcessingStatus.COMPLETED),
        (ProcessingStatus.COMPLETED, ProcessingStatus.QUEUED),
        (ProcessingStatus.QUEUED, ProcessingStatus.COMPLETED),
    ],
)
def test_invalid_processing_transitions_raise(current, target):
    with pytest.raises(InvalidLifecycleTransitionError):
        validate_processing_transition(current, target)


def test_lifecycle_service_registers_new_document_atomically():
    repo = _make_mock_repo()
    repo.find_version_by_checksum.return_value = None
    repo.create_document.side_effect = lambda doc: doc
    repo.create_version.side_effect = lambda ver: ver
    repo.set_current_version.side_effect = lambda doc_id, ver_id: DocumentRecord(
        id=doc_id, current_version_id=ver_id
    )
    repo.create_processing_job.side_effect = lambda job: job
    repo.append_audit_log.side_effect = lambda entry: entry

    service = DocumentLifecycleService(repo)
    doc, ver, job = service.register_new_document(
        original_filename="spec.pdf",
        stored_filename="uuid.pdf",
        storage_path="docs/v1/uuid.pdf",
        file_format=SupportedFileFormat.PDF,
        size_bytes=512,
        sha256_checksum=VALID_SHA256.upper(),
    )

    assert doc.current_version_id == ver.id
    assert ver.version_number == 1
    assert ver.sha256_checksum == VALID_SHA256
    assert job.status == ProcessingStatus.UPLOADED
    repo.transaction.assert_called_once()
    repo.create_document.assert_called_once()
    repo.create_version.assert_called_once()
    repo.create_processing_job.assert_called_once()
    repo.append_audit_log.assert_called_once()


def test_lifecycle_service_rejects_duplicate_checksum():
    existing_version = DocumentVersionRecord(
        document_id=uuid4(),
        version_number=1,
        original_filename="existing.pdf",
        stored_filename="existing.pdf",
        storage_path="docs/v1/existing.pdf",
        file_format=SupportedFileFormat.PDF,
        size_bytes=512,
        sha256_checksum=VALID_SHA256,
    )
    repo = _make_mock_repo()
    repo.find_version_by_checksum.return_value = existing_version

    service = DocumentLifecycleService(repo)

    with pytest.raises(DuplicateDocumentError):
        service.register_new_document(
            original_filename="duplicate.pdf",
            stored_filename="dup.pdf",
            storage_path="docs/v1/dup.pdf",
            file_format=SupportedFileFormat.PDF,
            size_bytes=512,
            sha256_checksum=VALID_SHA256,
        )

    repo.record_duplicate_detection.assert_called_once()
    repo.append_audit_log.assert_called_once()
    repo.create_document.assert_not_called()


def test_lifecycle_service_handles_concurrent_unique_checksum_violation():
    existing_version = DocumentVersionRecord(
        document_id=uuid4(),
        version_number=1,
        original_filename="existing.pdf",
        stored_filename="existing.pdf",
        storage_path="docs/v1/existing.pdf",
        file_format=SupportedFileFormat.PDF,
        size_bytes=512,
        sha256_checksum=VALID_SHA256,
    )
    repo = _make_mock_repo()
    repo.find_version_by_checksum.side_effect = [None, existing_version]
    repo.create_document.side_effect = lambda doc: doc
    repo.create_version.side_effect = UniqueChecksumViolationError("23505")

    service = DocumentLifecycleService(repo)

    with pytest.raises(DuplicateDocumentError):
        service.register_new_document(
            original_filename="race.pdf",
            stored_filename="race.pdf",
            storage_path="docs/v1/race.pdf",
            file_format=SupportedFileFormat.PDF,
            size_bytes=512,
            sha256_checksum=VALID_SHA256,
        )

    repo.record_duplicate_detection.assert_called_once()


def test_lifecycle_service_registers_new_version_and_supersedes_prior():
    doc_id = uuid4()
    v1 = DocumentVersionRecord(
        document_id=doc_id,
        version_number=1,
        original_filename="spec_v1.pdf",
        stored_filename="v1.pdf",
        storage_path=f"docs/{doc_id}/v1/v1.pdf",
        file_format=SupportedFileFormat.PDF,
        size_bytes=512,
        sha256_checksum=VALID_SHA256,
    )
    doc = DocumentRecord(id=doc_id, current_version_id=v1.id)

    repo = _make_mock_repo()
    repo.get_document.return_value = doc
    repo.find_version_by_checksum.return_value = None
    repo.get_current_version.return_value = v1
    repo.create_version.side_effect = lambda ver: ver
    repo.set_current_version.side_effect = lambda d_id, v_id: DocumentRecord(
        id=d_id, current_version_id=v_id
    )
    repo.create_processing_job.side_effect = lambda job: job

    service = DocumentLifecycleService(repo)
    new_checksum = "b" * 64
    updated_doc, v2, job = service.register_new_version(
        document_id=doc_id,
        original_filename="spec_v2.pdf",
        stored_filename="v2.pdf",
        storage_path=f"docs/{doc_id}/v2/v2.pdf",
        file_format=SupportedFileFormat.PDF,
        size_bytes=1024,
        sha256_checksum=new_checksum,
    )

    assert v2.version_number == 2
    assert v2.supersedes_version_id == v1.id
    assert updated_doc.current_version_id == v2.id
    assert job.document_version_id == v2.id
    repo.mark_version_superseded.assert_called_once_with(v1.id)
    assert repo.append_audit_log.call_count == 2


def test_transition_processing_status_sets_timestamps_attempts_and_audit():
    doc_id = uuid4()
    ver_id = uuid4()
    job = ProcessingJobRecord(
        document_id=doc_id,
        document_version_id=ver_id,
        status=ProcessingStatus.QUEUED,
        attempt_count=0,
    )
    updated_job = ProcessingJobRecord(
        id=job.id,
        document_id=doc_id,
        document_version_id=ver_id,
        status=ProcessingStatus.PROCESSING,
        attempt_count=1,
    )

    repo = _make_mock_repo()
    repo.get_processing_job.return_value = job
    repo.update_processing_job_status.return_value = updated_job

    service = DocumentLifecycleService(repo)
    result = service.transition_processing_status(job.id, ProcessingStatus.PROCESSING)

    assert result.status == ProcessingStatus.PROCESSING
    call_kwargs = repo.update_processing_job_status.call_args.kwargs
    assert call_kwargs["expected_status"] == ProcessingStatus.QUEUED
    assert call_kwargs["increment_attempt"] is True
    assert call_kwargs["started_at"] is not None
    assert call_kwargs["completed_at"] is None
    repo.append_audit_log.assert_called_once()
    assert repo.append_audit_log.call_args.args[0].action == AuditAction.PROCESSING_STARTED


def test_transition_processing_status_raises_on_concurrent_claim():
    job = ProcessingJobRecord(
        document_id=uuid4(),
        document_version_id=uuid4(),
        status=ProcessingStatus.QUEUED,
    )
    repo = _make_mock_repo()
    repo.get_processing_job.return_value = job
    repo.update_processing_job_status.return_value = None

    service = DocumentLifecycleService(repo)
    with pytest.raises(ConcurrentJobClaimError):
        service.transition_processing_status(job.id, ProcessingStatus.PROCESSING)


# --- Migration SQL structural verification (non-live PostgreSQL check) ---

def test_migration_sql_contains_hardened_constraints_triggers_and_rls():
    migration_path = (
        Path(__file__).resolve().parent.parent
        / "supabase"
        / "migrations"
        / "202612300001_initial_knowledge_platform_schema.sql"
    )
    assert migration_path.is_file()
    sql = migration_path.read_text(encoding="utf-8")

    for expected_fragment in (
        "uq_document_versions_doc_id_id UNIQUE (document_id, id)",
        "chk_no_self_supersession CHECK (supersedes_version_id IS DISTINCT FROM id)",
        "fk_supersedes_same_document",
        "fk_processing_jobs_version_same_document",
        "fk_duplicate_detections_version_same_document",
        "verify_current_version_ownership()",
        "CREATE CONSTRAINT TRIGGER trg_documents_current_version_ownership",
        "uq_document_versions_active_sha256",
        "uq_processing_jobs_active_per_version",
        "prevent_audit_log_mutation()",
        "trg_audit_logs_immutable",
        "REVOKE UPDATE, DELETE ON document_audit_logs",
        "ALTER TABLE documents ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE document_versions ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE processing_jobs ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE duplicate_detections ENABLE ROW LEVEL SECURITY",
        "ALTER TABLE document_audit_logs ENABLE ROW LEVEL SECURITY",
        "DROP TRIGGER IF EXISTS trg_documents_updated_at ON documents",
        "DROP TRIGGER IF EXISTS trg_processing_jobs_updated_at ON processing_jobs",
    ):
        assert expected_fragment in sql
