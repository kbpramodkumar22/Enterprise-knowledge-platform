from datetime import timezone
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.schemas.document_metadata import DocumentMetadata


def test_document_metadata_defaults():
    metadata = DocumentMetadata(file_format="PDF", page_count=3)

    assert isinstance(metadata.document_id, UUID)
    assert metadata.upload_date.tzinfo == timezone.utc
    assert metadata.file_format == "PDF"
    assert metadata.page_count == 3
    assert metadata.document_status == "pending_review"
    assert metadata.keywords == []
    assert metadata.title is None
    assert metadata.document_type is None
    assert metadata.subject is None
    assert metadata.summary is None
    assert metadata.language is None
    assert metadata.department is None
    assert metadata.document_owner is None


def test_document_metadata_allows_zero_pages():
    metadata = DocumentMetadata(file_format="PDF", page_count=0)
    assert metadata.page_count == 0


def test_document_metadata_rejects_negative_page_count():
    with pytest.raises(ValidationError):
        DocumentMetadata(file_format="PDF", page_count=-1)


def test_document_metadata_requires_file_format():
    with pytest.raises(ValidationError):
        DocumentMetadata()


def test_document_metadata_keywords_list_not_shared():
    first = DocumentMetadata(file_format="PDF")
    second = DocumentMetadata(file_format="PDF")
    first.keywords.append("siemens")

    assert second.keywords == []
