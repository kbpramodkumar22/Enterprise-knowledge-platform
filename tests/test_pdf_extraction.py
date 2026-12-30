import pytest

from app.services.pdf_service import extract_pdf_text
from tests.conftest import build_pdf_bytes


def test_extract_pdf_text_all_pages_populated(tmp_path):
    pdf_path = tmp_path / "multi.pdf"
    pdf_path.write_bytes(build_pdf_bytes(["Page one content", "Page two content"]))

    result = extract_pdf_text(str(pdf_path))

    assert result["filename"] == "multi.pdf"
    assert result["total_pages"] == 2
    assert result["pages_with_text"] == 2
    assert result["empty_pages"] == []
    assert result["text_found"] is True
    assert result["extraction_quality_percentage"] == 100.0
    assert "Page one content" in result["pages"][0]["text"]
    assert "Page two content" in result["pages"][1]["text"]


def test_extract_pdf_text_with_empty_page(tmp_path):
    pdf_path = tmp_path / "mixed.pdf"
    pdf_path.write_bytes(build_pdf_bytes(["First page only", ""]))

    result = extract_pdf_text(str(pdf_path))

    assert result["total_pages"] == 2
    assert result["pages_with_text"] == 1
    assert result["empty_pages"] == [2]
    assert result["text_found"] is True
    assert result["extraction_quality_percentage"] == 50.0


def test_extract_pdf_text_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        extract_pdf_text(str(tmp_path / "missing.pdf"))


def test_extract_pdf_text_non_pdf_raises(tmp_path):
    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("hello", encoding="utf-8")

    with pytest.raises(ValueError, match="Only PDF files are supported."):
        extract_pdf_text(str(txt_path))


def test_extract_endpoint_success(client):
    pdf_bytes = build_pdf_bytes(["Enterprise AI Knowledge Platform"])
    upload_response = client.post(
        "/documents/upload",
        files={"file": ("architecture.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_response.status_code == 200
    stored_filename = upload_response.json()["stored_filename"]

    extract_response = client.get(f"/documents/{stored_filename}/extract")

    assert extract_response.status_code == 200
    body = extract_response.json()
    assert body["document_metadata"]["file_format"] == "PDF"
    assert body["document_metadata"]["page_count"] == 1
    assert body["document_metadata"]["document_status"] == "pending_review"
    assert body["extraction"]["total_pages"] == 1
    assert body["extraction"]["text_found"] is True
    assert "Enterprise AI Knowledge Platform" in body["extraction"]["pages"][0]["text"]


def test_extract_endpoint_missing_document_returns_404(client):
    response = client.get("/documents/nonexistent.pdf/extract")

    assert response.status_code == 404
    assert response.json()["detail"] == "Document not found"


def test_extract_endpoint_rejects_unsupported_format(client):
    response = client.get("/documents/notes.txt/extract")

    assert response.status_code == 400
    assert response.json()["detail"] == "Unsupported file format for extraction"


def test_extract_endpoint_blocks_path_traversal(client):
    response = client.get("/documents/..%5Csecret.pdf/extract")

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid filename"


def test_extract_endpoint_corrupt_pdf_returns_422(client, isolated_upload_dir):
    corrupt_file = isolated_upload_dir / "corrupt.pdf"
    corrupt_file.write_bytes(b"not-a-valid-pdf")

    response = client.get("/documents/corrupt.pdf/extract")

    assert response.status_code == 422
    assert "PDF extraction failed:" in response.json()["detail"]
