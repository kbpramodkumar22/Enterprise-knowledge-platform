import hashlib
from pathlib import Path


def compute_sha256_bytes(data: bytes) -> str:
    """Return the lowercase 64-character SHA-256 hex digest for in-memory bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_sha256_file(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Stream a file in chunks and return its lowercase SHA-256 hex digest."""
    if not file_path.is_file():
        raise FileNotFoundError(f"Cannot compute checksum; file not found: {file_path}")

    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)

    return digest.hexdigest()
