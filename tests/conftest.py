from io import BytesIO
from uuid import UUID

from docx import Document
import openpyxl
from pptx import Presentation
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.core.auth import AuthenticatedUser, get_current_user
import app.main as main_module

DEFAULT_TEST_USER = AuthenticatedUser(
    user_id=UUID("11111111-1111-1111-1111-111111111111"),
    email="test-uploader@example.com",
    role="authenticated",
)


@pytest.fixture()
def isolated_upload_dir(tmp_path, monkeypatch):
    """Redirect UPLOAD_DIR to a temporary directory so real uploads are untouched."""
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(main_module, "UPLOAD_DIR", upload_dir)
    return upload_dir


@pytest.fixture()
def client(isolated_upload_dir, monkeypatch):
    """FastAPI TestClient backed by an isolated upload directory and offline Supabase."""
    monkeypatch.setattr(
        "app.services.supabase_sync_service.get_optional_supabase_client",
        lambda: None,
    )
    main_module.app.dependency_overrides[get_current_user] = lambda: DEFAULT_TEST_USER
    try:
        with TestClient(main_module.app) as test_client:
            yield test_client
    finally:
        main_module.app.dependency_overrides.clear()


def build_pdf_bytes(pages: list[str]) -> bytes:
    """Create an in-memory PDF with one page per string in `pages`."""
    doc = pymupdf.open()
    try:
        for text in pages:
            page = doc.new_page()
            if text:
                page.insert_text((72, 72), text)
        return doc.tobytes()
    finally:
        doc.close()
