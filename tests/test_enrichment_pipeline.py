from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

from postgrest.exceptions import APIError
import pytest

from app.api.enrichment_routes import get_enrichment_dependencies
from app.core.auth import AuthenticatedUser, get_current_user
from app.core.config import LLMSettings
from app.main import app
from app.repositories.base import DocumentRepository, StorageRepository
from app.repositories.enrichment_repository import (
    DuplicateEnrichmentError,
    EnrichmentRepository,
    SupabaseEnrichmentRepository,
)
from app.schemas.ai_enrichment import (
    AIMetadataOutput,
    DocumentEnrichmentRecord,
    EnrichmentStatus,
    LLMGenerationResult,
    LLMTokenUsage,
)
from app.schemas.persistence import (
    DocumentRecord,
    DocumentVersionRecord,
    ReviewStatus,
    SupportedFileFormat,
)
from app.services.enrichment_service import (
    MetadataEnrichmentService,
    assess_extraction_quality,
    flatten_extracted_text,
)
from app.services.llm.base import LLMProvider, LLMTimeoutError
from tests.conftest import build_pdf_bytes
from tests.test_llm_providers import VALID_METADATA_DICT


# --- Extraction quality & flattening tests ---

def test_assess_extraction_quality_handles_empty_short_and_low_quality():
    empty = assess_extraction_quality({"text_found": False, "total_characters": 0})
    assert empty.is_sufficient_for_ai is False

    short = assess_extraction_quality(
        {"text_found": True, "total_characters": 10, "extraction_quality_percentage": 100.0},
        min_characters=40,
    )
    assert short.is_sufficient_for_ai is False

    low_pct = assess_extraction_quality(
        {"text_found": True, "total_characters": 200, "extraction_quality_percentage": 10.0},
        min_quality_pct=20.0,
    )
    assert low_pct.is_sufficient_for_ai is False

    good = assess_extraction_quality(
        {"text_found": True, "total_characters": 200, "extraction_quality_percentage": 80.0},
        min_quality_pct=20.0,
        min_characters=40,
    )
    assert good.is_sufficient_for_ai is True


def test_flatten_extracted_text_supports_all_formats():
    assert "Hello" in flatten_extracted_text({"pages": [{"page_number": 1, "text": "Hello"}]})
    assert "Para1" in flatten_extracted_text({"paragraphs": ["Para1"], "tables": []})
    assert "Val1" in flatten_extracted_text(
        {"sheets": [{"sheet_name": "S1", "rows": [["Col", "Val1"]]}]}
    )
    assert "Slide1" in flatten_extracted_text({"slides": [{"slide_number": 1, "text": "Slide1"}]})


# --- Repository tests ---

def test_supabase_enrichment_repo_duplicate_and_save_rpc():
    mock_client = MagicMock()
    mock_client.table.return_value.insert.return_value.execute.side_effect = APIError(
        {"message": "duplicate key", "code": "23505"}
    )
    repo = SupabaseEnrichmentRepository(mock_client)
    rec = DocumentEnrichmentRecord(
        document_id=uuid4(),
        document_version_id=uuid4(),
        provider="gemini",
        model="gemini-2.5-flash",
    )
    with pytest.raises(DuplicateEnrichmentError):
        repo.create_enrichment(rec)

    now = datetime.now(timezone.utc).isoformat()
    mock_client.rpc.return_value.execute.return_value.data = {
        "status": "updated",
        "enrichment": {
            "id": str(rec.id),
            "document_id": str(rec.document_id),
            "document_version_id": str(rec.document_version_id),
            "status": "completed",
            "provider": "gemini",
            "model": "gemini-2.5-flash",
            "metadata": VALID_METADATA_DICT,
            "created_at": now,
            "updated_at": now,
        },
    }
    saved = repo.save_enrichment_result(
        rec.id,
        status=EnrichmentStatus.COMPLETED,
        metadata=AIMetadataOutput.model_validate(VALID_METADATA_DICT),
    )
    assert saved.status == EnrichmentStatus.COMPLETED
    mock_client.rpc.assert_called_once()


# --- Pipeline service tests ---

def _setup_pipeline_mocks(pdf_bytes: bytes, existing_enrichment=None):
    doc_id = uuid4()
    ver_id = uuid4()
    doc = DocumentRecord(id=doc_id, current_version_id=ver_id, uploader_id=uuid4())
    ver = DocumentVersionRecord(
        id=ver_id,
        document_id=doc_id,
        version_number=1,
        original_filename="manual.pdf",
        stored_filename="manual.pdf",
        storage_path="uploads/manual.pdf",
        file_format=SupportedFileFormat.PDF,
        size_bytes=len(pdf_bytes),
        sha256_checksum="a" * 64,
    )

    doc_repo = MagicMock(spec=DocumentRepository)
    doc_repo.get_document.return_value = doc
    doc_repo.get_current_version.return_value = ver

    storage_repo = MagicMock(spec=StorageRepository)
    storage_repo.download_object.return_value = pdf_bytes

    enrichment_repo = MagicMock(spec=EnrichmentRepository)
    enrichment_repo.get_latest_for_version.return_value = existing_enrichment
    enrichment_repo.create_enrichment.side_effect = lambda r: r
    enrichment_repo.save_enrichment_result.side_effect = (
        lambda eid, **kwargs: DocumentEnrichmentRecord(
            id=eid,
            document_id=doc_id,
            document_version_id=ver_id,
            provider="gemini",
            model="gemini-2.5-flash",
            **kwargs,
        )
    )

    llm = MagicMock(spec=LLMProvider)
    llm.provider_name = "gemini"
    llm.model_name = "gemini-2.5-flash"
    llm.generate_structured_metadata.return_value = LLMGenerationResult(
        provider="gemini",
        model="gemini-2.5-flash",
        parsed_metadata=AIMetadataOutput.model_validate(VALID_METADATA_DICT),
        token_usage=LLMTokenUsage(total_tokens=150),
        latency_ms=42,
    )

    settings = LLMSettings(_env_file=None, gemini_api_key="fake-key")
    service = MetadataEnrichmentService(
        doc_repo=doc_repo,
        storage_repo=storage_repo,
        enrichment_repo=enrichment_repo,
        llm_provider=llm,
        settings=settings,
    )
    return service, doc, enrichment_repo, llm


def test_pipeline_enriches_valid_pdf():
    pdf_bytes = build_pdf_bytes(["This is a sufficiently long Siemens engineering document for AI enrichment."])
    service, doc, enrichment_repo, llm = _setup_pipeline_mocks(pdf_bytes)

    result = service.enrich_document(doc.id, actor_id=doc.uploader_id)

    assert result.status == EnrichmentStatus.COMPLETED
    assert result.metadata is not None
    assert result.metadata.title == "Siemens Grid Automation Guide"
    llm.generate_structured_metadata.assert_called_once()


def test_pipeline_skips_empty_document_without_calling_llm():
    pdf_bytes = build_pdf_bytes([""])
    service, doc, _, llm = _setup_pipeline_mocks(pdf_bytes)

    result = service.enrich_document(doc.id, actor_id=doc.uploader_id)

    assert result.status == EnrichmentStatus.SKIPPED_LOW_QUALITY
    llm.generate_structured_metadata.assert_not_called()


def test_pipeline_prevents_duplicate_processing_and_allows_retry_only_on_failed():
    pdf_bytes = build_pdf_bytes(["Valid long text content for testing duplicate prevention."])
    completed = DocumentEnrichmentRecord(
        document_id=uuid4(),
        document_version_id=uuid4(),
        status=EnrichmentStatus.COMPLETED,
        provider="gemini",
        model="gemini-2.5-flash",
    )
    service, doc, _, _ = _setup_pipeline_mocks(pdf_bytes, existing_enrichment=completed)
    with pytest.raises(DuplicateEnrichmentError):
        service.enrich_document(doc.id)

    failed = completed.model_copy(update={"status": EnrichmentStatus.FAILED})
    service_retry, doc_retry, _, _ = _setup_pipeline_mocks(pdf_bytes, existing_enrichment=failed)
    with pytest.raises(DuplicateEnrichmentError):
        service_retry.enrich_document(doc_retry.id, allow_retry=False)

    retried = service_retry.enrich_document(doc_retry.id, allow_retry=True)
    assert retried.status == EnrichmentStatus.COMPLETED


def test_pipeline_persists_failed_status_on_provider_timeout():
    pdf_bytes = build_pdf_bytes(["Valid long text content for testing timeout handling."])
    service, doc, enrichment_repo, llm = _setup_pipeline_mocks(pdf_bytes)
    llm.generate_structured_metadata.side_effect = LLMTimeoutError("Timed out")

    with pytest.raises(LLMTimeoutError):
        service.enrich_document(doc.id)

    save_kwargs = enrichment_repo.save_enrichment_result.call_args.kwargs
    assert save_kwargs["status"] == EnrichmentStatus.FAILED
    assert "LLMTimeoutError" in save_kwargs["error_message"]


def test_pipeline_handles_unsupported_format_safely():
    pdf_bytes = b"plain text"
    service, doc, enrichment_repo, llm = _setup_pipeline_mocks(pdf_bytes)
    # Override stored filename to unsupported extension
    service._doc_repo.get_current_version.return_value.stored_filename = "notes.txt"

    with pytest.raises(ValueError, match="Unsupported file format"):
        service.enrich_document(doc.id)

    assert enrichment_repo.save_enrichment_result.call_args.kwargs["status"] == EnrichmentStatus.FAILED
    llm.generate_structured_metadata.assert_not_called()


# --- API authorization & endpoint tests ---

def test_enrichment_endpoints_auth_and_flow(client):
    owner_id = uuid4()
    other_user_id = uuid4()
    doc_id = uuid4()
    ver_id = uuid4()

    owner_user = AuthenticatedUser(user_id=owner_id, email="owner@example.com")
    other_user = AuthenticatedUser(user_id=other_user_id, email="other@example.com")

    doc = DocumentRecord(
        id=doc_id,
        current_version_id=ver_id,
        uploader_id=owner_id,
        document_owner_id=owner_id,
        review_status=ReviewStatus.APPROVED,
    )
    doc_repo = MagicMock()
    doc_repo.get_document.return_value = doc
    storage_repo = MagicMock()
    enrichment_repo = MagicMock()
    enrichment_rec = DocumentEnrichmentRecord(
        document_id=doc_id,
        document_version_id=ver_id,
        status=EnrichmentStatus.COMPLETED,
        provider="gemini",
        model="gemini-2.5-flash",
        metadata=AIMetadataOutput.model_validate(VALID_METADATA_DICT),
    )
    enrichment_repo.get_latest_for_document.return_value = enrichment_rec
    settings = LLMSettings(_env_file=None, gemini_api_key="fake-key")

    app.dependency_overrides[get_enrichment_dependencies] = lambda: (
        doc_repo,
        storage_repo,
        enrichment_repo,
        settings,
    )
    try:
        # Unauthorized user blocked with 403
        app.dependency_overrides[get_current_user] = lambda: other_user
        assert client.post(f"/documents/{doc_id}/enrich").status_code == 403
        assert client.get(f"/documents/{doc_id}/metadata").status_code == 403

        # Owner can retrieve metadata and status
        app.dependency_overrides[get_current_user] = lambda: owner_user
        meta_res = client.get(f"/documents/{doc_id}/metadata")
        assert meta_res.status_code == 200
        assert meta_res.json()["metadata"]["title"] == "Siemens Grid Automation Guide"

        status_res = client.get(f"/documents/{doc_id}/enrichment-status")
        assert status_res.status_code == 200
        assert status_res.json()["status"] == "completed"
    finally:
        app.dependency_overrides.clear()


def test_migration_0004_preserves_approved_human_metadata():
    migration_path = (
        Path(__file__).resolve().parent.parent
        / "supabase"
        / "migrations"
        / "202612310004_ai_metadata_enrichment.sql"
    )
    assert migration_path.is_file()
    sql = migration_path.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS document_enrichments" in sql
    assert "uq_document_enrichments_active_or_done" in sql
    assert "v_doc.review_status <> 'approved'" in sql
    assert "ALTER TABLE document_enrichments ENABLE ROW LEVEL SECURITY" in sql
