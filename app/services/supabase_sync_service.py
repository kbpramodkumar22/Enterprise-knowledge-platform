import logging
from pathlib import Path
from uuid import UUID

from app.core.supabase_client import get_optional_supabase_client
from app.repositories.supabase_document_repository import SupabaseDocumentRepository
from app.repositories.supabase_storage_repository import SupabaseStorageRepository
from app.services.checksum_service import compute_sha256_file
from app.services.document_lifecycle_service import DuplicateDocumentError

logger = logging.getLogger(__name__)

DEFAULT_STORAGE_BUCKET = "documents"


def _cleanup_storage_object(
    storage_repo: SupabaseStorageRepository, bucket: str, path: str
) -> None:
    try:
        storage_repo.delete_object(bucket, path)
    except Exception:
        logger.warning("Failed to clean up Supabase Storage object after rollback")


def try_persist_upload_to_supabase(
    *,
    local_file_path: Path,
    original_filename: str,
    stored_filename: str,
    file_format: str,
    mime_type: str | None,
    size_bytes: int,
    uploader_id: UUID | None = None,
    uploader_email: str | None = None,
    department: str | None = None,
) -> bool:
    """
    Attempt to persist an uploaded file to Supabase Storage + PostgreSQL atomically.

    Raises DuplicateDocumentError on SHA-256 duplicate detection (never falls back to
    local storage for business-rule rejections). Returns False only when Supabase is
    unconfigured or an infrastructure error occurs.
    """
    client = get_optional_supabase_client()
    if client is None:
        return False

    storage_repo = SupabaseStorageRepository(client)
    doc_repo = SupabaseDocumentRepository(client)
    storage_path = f"uploads/{stored_filename}"
    uploaded_to_storage = False

    try:
        checksum = compute_sha256_file(local_file_path)
        payload = local_file_path.read_bytes()
        storage_repo.upload_object(
            bucket=DEFAULT_STORAGE_BUCKET,
            path=storage_path,
            data=payload,
            content_type=mime_type,
        )
        uploaded_to_storage = True

        doc_repo.register_new_document_atomic(
            original_filename=original_filename,
            stored_filename=stored_filename,
            storage_bucket=DEFAULT_STORAGE_BUCKET,
            storage_path=storage_path,
            file_format=file_format,
            mime_type=mime_type,
            size_bytes=size_bytes,
            sha256_checksum=checksum,
            department=department,
            uploader_id=uploader_id,
            uploader_email=uploader_email,
        )
        return True
    except DuplicateDocumentError:
        if uploaded_to_storage:
            _cleanup_storage_object(storage_repo, DEFAULT_STORAGE_BUCKET, storage_path)
        raise
    except Exception as exc:
        logger.warning(
            "Supabase persistence unavailable; keeping local fallback (%s)",
            type(exc).__name__,
        )
        if uploaded_to_storage:
            _cleanup_storage_object(storage_repo, DEFAULT_STORAGE_BUCKET, storage_path)
        return False


def try_fetch_from_supabase_storage(stored_filename: str, destination: Path) -> bool:
    """Attempt to download a file from Supabase Storage to `destination` as a fallback."""
    client = get_optional_supabase_client()
    if client is None:
        return False

    storage_repo = SupabaseStorageRepository(client)
    try:
        data = storage_repo.download_object(DEFAULT_STORAGE_BUCKET, f"uploads/{stored_filename}")
        destination.write_bytes(data)
        return True
    except Exception as exc:
        logger.warning("Supabase Storage fetch failed (%s)", type(exc).__name__)
        return False
