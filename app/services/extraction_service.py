from pathlib import Path
from typing import Callable

from app.services.docx_service import extract_docx_text
from app.services.pdf_service import extract_pdf_text
from app.services.pptx_service import extract_pptx_text
from app.services.xlsx_service import extract_xlsx_text

EXTRACTION_HANDLERS: dict[str, Callable[[str], dict]] = {
    ".pdf": extract_pdf_text,
    ".docx": extract_docx_text,
    ".xlsx": extract_xlsx_text,
    ".pptx": extract_pptx_text,
}

SUPPORTED_EXTRACTION_EXTENSIONS = frozenset(EXTRACTION_HANDLERS.keys())


def extract_document_content(file_path: Path) -> dict:
    """Dispatch document extraction to the appropriate format-specific service."""
    extension = file_path.suffix.lower()
    handler = EXTRACTION_HANDLERS.get(extension)
    if handler is None:
        raise ValueError(f"Unsupported file format for extraction: {extension or 'unknown'}")
    return handler(str(file_path))
