from datetime import datetime, timezone
from unittest.mock import MagicMock, patch
from uuid import uuid4

from postgrest.exceptions import APIError
import pytest

from app.repositories.base import DocumentRepository, StorageRepository
from app.repositories.supabase_document_repository import SupabaseDocumentRepository
from app.repositories.supabase_storage_repository import SupabaseStorageRepository
from app.schemas.persistence import (
    DocumentRecord,
    DocumentVersionRecord,
    ProcessingJobRecord,
    ProcessingStatus,
    SupportedFileFormat,
)
from app.services.document_lifecycle_service import (
    ConcurrentJobClaimError,
    DuplicateDocumentError,
    UniqueChecksumViolationError,
)
from app.services.supabase_sync_service import (
    try_fetch_from_supabase_storage,
    try_persist_upload_to_supabase,
)


VALID_SHA256 = "a" * 64


# --- Protocol conformance ---

def test_supabase_repositories_implement_protocols():
    mock_client = MagicMock()
    assert isinstance(SupabaseDocumentRepository(mock_client), DocumentRepository)
    assert isinstance(SupabaseStorageRepository(mock_client), StorageRepository)


# --- SupabaseStorageRepository tests ---

def test_storage_repo_upload_download_delete_and_signed_url():
    mock_client = MagicMock()
    bucket_api = mock_client.storage.from_.return_value
    bucket_api.download.return_value = b"pdf-bytes"
    bucket_api.create_signed_url.return_value = {"signedURL": "https://signed.example/doc.pdf"}

    repo = SupabaseStorageRepository(mock_client)
    uploaded_path = repo.upload_object("documents", "uploads/a.pdf", b"pdf-bytes", "application/pdf")

    assert uploaded_path == "uploads/a.pdf"
    bucket_api.upload.assert_called_once()
    assert repo.download_object("documents", "uploads/a.pdf") == b"pdf-bytes"
    assert repo.get_signed_url("documents", "uploads/a.pdf", 600) == "https://signed.example/doc.pdf"
    repo.delete_object("documents", "uploads/a.pdf")
    bucket_api.remove.assert_called_once_with(["uploads/a.pdf"])


@pytest.mark.parametrize("bad_bucket", ["", "BAD_BUCKET", "../escape", "a"])
def test_storage_repo_rejects_invalid_bucket(bad_bucket):
    repo = SupabaseStorageRepository(MagicMock())
    with pytest.raises(ValueError, match="Invalid Supabase Storage bucket name"):
        repo.upload_object(bad_bucket, "uploads/a.pdf", b"data")


@pytest.mark.parametrize("bad_path", ["../a.pdf", "/abs/a.pdf", "uploads\\a.pdf"])
def test_storage_repo_rejects_unsafe_path(bad_path):
    repo = SupabaseStorageRepository(MagicMock())
    with pytest.raises(ValueError):
        repo.upload_object("documents", bad_path, b"data")


@pytest.mark.parametrize("bad_ext_path", ["uploads/a.txt", "uploads/a.exe", "uploads/noext"])
def test_storage_repo_rejects_unsupported_extension(bad_ext_path):
    repo = SupabaseStorageRepository(MagicMock())
    with pytest.raises(ValueError, match="Unsupported file format"):
        repo.upload_object("documents", bad_ext_path, b"data")


# --- SupabaseDocumentRepository tests ---

def test_document_repo_register_new_document_atomic_success():
    doc_id = uuid4()
    ver_id = uuid4()
    job_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()

    mock_client = MagicMock()
    mock_client.rpc.return_value.execute.return_value.data = {
        "status": "created",
        "document": {"id": str(doc_id), "current_version_id": str(ver_id), "created_at": now, "updated_at": now},
        "version": {
            "id": str(ver_id),
            "document_id": str(doc_id),
            "version_number": 1,
            "is_current": True,
            "original_filename": "spec.pdf",
            "stored_filename": "abc.pdf",
            "storage_bucket": "documents",
            "storage_path": "uploads/abc.pdf",
            "file_format": "PDF",
            "size_bytes": 128,
            "sha256_checksum": VALID_SHA256,
            "created_at": now,
        },
        "job": {
            "id": str(job_id),
            "document_id": str(doc_id),
            "document_version_id": str(ver_id),
            "status": "uploaded",
            "attempt_count": 0,
            "created_at": now,
            "updated_at": now,
        },
    }

    repo = SupabaseDocumentRepository(mock_client)
    doc, ver, job = repo.register_new_document_atomic(
        original_filename="spec.pdf",
        stored_filename="abc.pdf",
        storage_bucket="documents",
        storage_path="uploads/abc.pdf",
        file_format=SupportedFileFormat.PDF,
        mime_type="application/pdf",
        size_bytes=128,
        sha256_checksum=VALID_SHA256,
    )

    assert isinstance(doc, DocumentRecord)
    assert doc.id == doc_id
    assert isinstance(ver, DocumentVersionRecord)
    assert ver.version_number == 1
    assert isinstance(job, ProcessingJobRecord)
    assert job.status == ProcessingStatus.UPLOADED
    mock_client.rpc.assert_called_once()


def test_document_repo_register_new_document_atomic_duplicate():
    doc_id = uuid4()
    ver_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()

    mock_client = MagicMock()
    mock_client.rpc.return_value.execute.return_value.data = {
        "status": "duplicate",
        "existing_version": {
            "id": str(ver_id),
            "document_id": str(doc_id),
            "version_number": 1,
            "is_current": True,
            "original_filename": "spec.pdf",
            "stored_filename": "abc.pdf",
            "storage_bucket": "documents",
            "storage_path": "uploads/abc.pdf",
            "file_format": "PDF",
            "size_bytes": 128,
            "sha256_checksum": VALID_SHA256,
            "created_at": now,
        },
    }

    repo = SupabaseDocumentRepository(mock_client)
    with pytest.raises(DuplicateDocumentError):
        repo.register_new_document_atomic(
            original_filename="dup.pdf",
            stored_filename="dup.pdf",
            storage_bucket="documents",
            storage_path="uploads/dup.pdf",
            file_format="PDF",
            mime_type="application/pdf",
            size_bytes=128,
            sha256_checksum=VALID_SHA256,
        )


def test_document_repo_transition_processing_job_atomic_conflict():
    mock_client = MagicMock()
    mock_client.rpc.return_value.execute.return_value.data = {"status": "conflict"}

    repo = SupabaseDocumentRepository(mock_client)
    with pytest.raises(ConcurrentJobClaimError):
        repo.transition_processing_job_atomic(
            uuid4(),
            expected_status=ProcessingStatus.QUEUED,
            target_status=ProcessingStatus.PROCESSING,
            increment_attempt=True,
        )


def test_document_repo_create_version_translates_23505():
    mock_client = MagicMock()
    mock_client.table.return_value.insert.return_value.execute.side_effect = APIError(
        {"message": "duplicate key value violates unique constraint", "code": "23505"}
    )

    repo = SupabaseDocumentRepository(mock_client)
    version = DocumentVersionRecord(
        document_id=uuid4(),
        version_number=1,
        original_filename="a.pdf",
        stored_filename="a.pdf",
        storage_path="uploads/a.pdf",
        file_format=SupportedFileFormat.PDF,
        size_bytes=10,
        sha256_checksum=VALID_SHA256,
    )
    with pytest.raises(UniqueChecksumViolationError):
        repo.create_version(version)


# --- Local fallback integration tests ---

def test_supabase_sync_falls_back_gracefully_when_rpc_fails_and_cleans_storage(tmp_path):
    local_file = tmp_path / "doc.pdf"
    local_file.write_bytes(b"%PDF-1.4 sample")

    mock_client = MagicMock()
    mock_client.rpc.side_effect = RuntimeError("RPC unavailable")

    with patch("app.services.supabase_sync_service.get_optional_supabase_client", return_value=mock_client):
        ok = try_persist_upload_to_supabase(
            local_file_path=local_file,
            original_filename="doc.pdf",
            stored_filename="uuid.pdf",
            file_format="PDF",
            mime_type="application/pdf",
            size_bytes=local_file.stat().st_size,
        )

    assert ok is False
    mock_client.storage.from_.return_value.upload.assert_called_once()
    mock_client.storage.from_.return_value.remove.assert_called_once_with(["uploads/uuid.pdf"])


def test_supabase_storage_fetch_returns_false_when_unconfigured(tmp_path):
    with patch("app.services.supabase_sync_service.get_optional_supabase_client", return_value=None):
        assert try_fetch_from_supabase_storage("missing.pdf", tmp_path / "missing.pdf") is False


def test_supabase_sync_re_raises_duplicate_and_cleans_storage(tmp_path):
    local_file = tmp_path / "dup.pdf"
    local_file.write_bytes(b"%PDF-1.4 duplicate")
    doc_id = uuid4()
    ver_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()

    mock_client = MagicMock()
    mock_client.rpc.return_value.execute.return_value.data = {
        "status": "duplicate",
        "existing_version": {
            "id": str(ver_id),
            "document_id": str(doc_id),
            "version_number": 1,
            "is_current": True,
            "original_filename": "orig.pdf",
            "stored_filename": "orig.pdf",
            "storage_bucket": "documents",
            "storage_path": "uploads/orig.pdf",
            "file_format": "PDF",
            "size_bytes": 18,
            "sha256_checksum": VALID_SHA256,
            "created_at": now,
        },
    }

    with patch("app.services.supabase_sync_service.get_optional_supabase_client", return_value=mock_client):
        with pytest.raises(DuplicateDocumentError):
            try_persist_upload_to_supabase(
                local_file_path=local_file,
                original_filename="dup.pdf",
                stored_filename="dup-uuid.pdf",
                file_format="PDF",
                mime_type="application/pdf",
                size_bytes=local_file.stat().st_size,
            )

    mock_client.storage.from_.return_value.upload.assert_called_once()
    mock_client.storage.from_.return_value.remove.assert_called_once_with(["uploads/dup-uuid.pdf"])


def test_upload_endpoint_returns_409_on_duplicate_and_cleans_local_file(
    client, isolated_upload_dir, monkeypatch
):
    doc_id = uuid4()
    ver_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()

    mock_client = MagicMock()
    mock_client.rpc.return_value.execute.return_value.data = {
        "status": "duplicate",
        "existing_version": {
            "id": str(ver_id),
            "document_id": str(doc_id),
            "version_number": 1,
            "is_current": True,
            "original_filename": "orig.pdf",
            "stored_filename": "orig.pdf",
            "storage_bucket": "documents",
            "storage_path": "uploads/orig.pdf",
            "file_format": "PDF",
            "size_bytes": 12,
            "sha256_checksum": VALID_SHA256,
            "created_at": now,
        },
    }
    monkeypatch.setattr(
        "app.services.supabase_sync_service.get_optional_supabase_client",
        lambda: mock_client,
    )

    response = client.post(
        "/documents/upload",
        files={"file": ("dup.pdf", b"%PDF-1.4 dup", "application/pdf")},
    )

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["message"] == "Duplicate document detected"
    assert detail["existing_document_id"] == str(doc_id)
    assert detail["existing_version_id"] == str(ver_id)
    assert detail["existing_version_number"] == 1
    assert detail["sha256_checksum"] == VALID_SHA256
    assert list(isolated_upload_dir.iterdir()) == []
    mock_client.storage.from_.return_value.remove.assert_called_once()


def test_upload_endpoint_falls_back_to_local_on_infrastructure_failure(
    client, isolated_upload_dir, monkeypatch
):
    mock_client = MagicMock()
    mock_client.rpc.side_effect = RuntimeError("Supabase RPC timeout")
    monkeypatch.setattr(
        "app.services.supabase_sync_service.get_optional_supabase_client",
        lambda: mock_client,
    )

    response = client.post(
        "/documents/upload",
        files={"file": ("report.pdf", b"%PDF-1.4 report", "application/pdf")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "uploaded"
    assert (isolated_upload_dir / body["stored_filename"]).is_file()
