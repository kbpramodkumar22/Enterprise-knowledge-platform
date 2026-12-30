from pathlib import Path
import pytest

from app.main import MAX_FILE_SIZE


@pytest.mark.parametrize(
    ("filename", "content_type"),
    [
        ("report.pdf", "application/pdf"),
        ("spec.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("metrics.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        ("slides.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ],
)
def test_upload_allowed_extensions(client, isolated_upload_dir, filename, content_type):
    payload = b"sample-document-content"
    response = client.post(
        "/documents/upload",
        files={"file": (filename, payload, content_type)},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "uploaded"
    assert body["original_filename"] == filename
    assert body["size_bytes"] == len(payload)
    assert Path(body["stored_filename"]).suffix == Path(filename).suffix

    stored_file = isolated_upload_dir / body["stored_filename"]
    assert stored_file.is_file()
    assert stored_file.read_bytes() == payload


@pytest.mark.parametrize("filename", ["notes.txt", "script.exe", "README", "archive.zip"])
def test_upload_rejects_unsupported_extension(client, isolated_upload_dir, filename):
    response = client.post(
        "/documents/upload",
        files={"file": (filename, b"invalid", "application/octet-stream")},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Unsupported file format"
    assert list(isolated_upload_dir.iterdir()) == []


def test_upload_rejects_file_exceeding_max_size(client, isolated_upload_dir):
    oversized_payload = b"a" * (MAX_FILE_SIZE + 1)
    response = client.post(
        "/documents/upload",
        files={"file": ("oversized.pdf", oversized_payload, "application/pdf")},
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "File exceeds the 10 MB upload limit"
    assert list(isolated_upload_dir.iterdir()) == []
