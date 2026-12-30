import re
from pathlib import PurePosixPath

from supabase import Client

from app.repositories.base import validate_storage_path

ALLOWED_STORAGE_EXTENSIONS = frozenset({".pdf", ".docx", ".xlsx", ".pptx"})
_BUCKET_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,62}$")


def validate_bucket_name(bucket: str) -> str:
    """Validate that a Supabase Storage bucket name is non-empty and safe."""
    cleaned = bucket.strip()
    if not _BUCKET_NAME_RE.match(cleaned):
        raise ValueError(f"Invalid Supabase Storage bucket name: {bucket!r}")
    return cleaned


def validate_storage_extension(path: str) -> str:
    """Validate that the storage object path has an allowed document extension."""
    suffix = PurePosixPath(path).suffix.lower()
    if suffix not in ALLOWED_STORAGE_EXTENSIONS:
        raise ValueError(f"Unsupported file format for storage: {suffix or 'unknown'}")
    return suffix


class SupabaseStorageRepository:
    """Supabase Storage adapter implementing `StorageRepository` for private buckets."""

    def __init__(self, client: Client):
        self._client = client

    def upload_object(
        self, bucket: str, path: str, data: bytes, content_type: str | None = None
    ) -> str:
        safe_bucket = validate_bucket_name(bucket)
        safe_path = validate_storage_path(path)
        validate_storage_extension(safe_path)

        file_options: dict[str, str] = {"upsert": "false"}
        if content_type:
            file_options["content-type"] = content_type

        self._client.storage.from_(safe_bucket).upload(
            path=safe_path,
            file=data,
            file_options=file_options,
        )
        return safe_path

    def download_object(self, bucket: str, path: str) -> bytes:
        safe_bucket = validate_bucket_name(bucket)
        safe_path = validate_storage_path(path)
        return self._client.storage.from_(safe_bucket).download(safe_path)

    def delete_object(self, bucket: str, path: str) -> None:
        safe_bucket = validate_bucket_name(bucket)
        safe_path = validate_storage_path(path)
        self._client.storage.from_(safe_bucket).remove([safe_path])

    def get_signed_url(self, bucket: str, path: str, expires_in_seconds: int = 3600) -> str:
        safe_bucket = validate_bucket_name(bucket)
        safe_path = validate_storage_path(path)
        if expires_in_seconds <= 0:
            raise ValueError("expires_in_seconds must be positive")

        result = self._client.storage.from_(safe_bucket).create_signed_url(
            safe_path, expires_in_seconds
        )
        if isinstance(result, dict):
            url = result.get("signedURL") or result.get("signedUrl") or result.get("signed_url")
            if url:
                return str(url)
        raise RuntimeError("Supabase Storage did not return a signed URL")
