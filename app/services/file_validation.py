from datetime import datetime
from pathlib import Path
from typing import Any


def validate_source_file(file_path: str, expected_extension: str) -> Path:
    """Validate that `file_path` exists, is a regular file, and matches `expected_extension`."""
    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")

    if path.suffix.lower() != expected_extension.lower():
        raise ValueError(f"Only {expected_extension.upper()} files are supported.")

    return path


def serialize_core_properties(properties: Any) -> dict[str, str | None]:
    """Safely extract common Office core document properties as JSON-serializable strings."""
    if properties is None:
        return {}

    def _to_str(value: Any) -> str | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            return value.isoformat()
        text = str(value).strip()
        return text or None

    return {
        "title": _to_str(getattr(properties, "title", None)),
        "author": _to_str(getattr(properties, "author", None) or getattr(properties, "creator", None)),
        "subject": _to_str(getattr(properties, "subject", None)),
        "created": _to_str(getattr(properties, "created", None)),
        "modified": _to_str(getattr(properties, "modified", None)),
    }
