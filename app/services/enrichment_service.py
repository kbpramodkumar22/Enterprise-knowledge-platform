from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from app.core.config import LLMSettings
from app.repositories.base import DocumentRepository, StorageRepository
from app.repositories.enrichment_repository import (
    DuplicateEnrichmentError,
    EnrichmentRepository,
)
from app.schemas.ai_enrichment import (
    DocumentEnrichmentRecord,
    EnrichmentStatus,
    ExtractionQualityAssessment,
)
from app.services.extraction_service import extract_document_content
from app.services.llm.base import LLMProvider


def assess_extraction_quality(
    extraction_result: dict,
    *,
    min_quality_pct: float = 20.0,
    min_characters: int = 40,
) -> ExtractionQualityAssessment:
    """Assess whether extracted document text is sufficient for AI metadata enrichment."""
    text_found = bool(extraction_result.get("text_found"))
    total_chars = int(extraction_result.get("total_characters") or 0)
    quality_pct = extraction_result.get("extraction_quality_percentage")

    if not text_found or total_chars == 0:
        return ExtractionQualityAssessment(
            text_found=text_found,
            total_characters=total_chars,
            quality_percentage=quality_pct,
            is_sufficient_for_ai=False,
            reason="Document contains no extractable text.",
        )

    if total_chars < min_characters:
        return ExtractionQualityAssessment(
            text_found=text_found,
            total_characters=total_chars,
            quality_percentage=quality_pct,
            is_sufficient_for_ai=False,
            reason=(
                f"Extracted text ({total_chars} chars) is below the minimum "
                f"threshold ({min_characters} chars)."
            ),
        )

    if quality_pct is not None and float(quality_pct) < min_quality_pct:
        return ExtractionQualityAssessment(
            text_found=text_found,
            total_characters=total_chars,
            quality_percentage=float(quality_pct),
            is_sufficient_for_ai=False,
            reason=(
                f"Extraction quality ({quality_pct}%) is below the minimum "
                f"threshold ({min_quality_pct}%)."
            ),
        )

    return ExtractionQualityAssessment(
        text_found=text_found,
        total_characters=total_chars,
        quality_percentage=float(quality_pct) if quality_pct is not None else None,
        is_sufficient_for_ai=True,
    )


def flatten_extracted_text(extraction_result: dict) -> str:
    """Convert structured PDF/DOCX/XLSX/PPTX extraction output into clean plain text."""
    parts: list[str] = []

    if "pages" in extraction_result:
        for page in extraction_result["pages"]:
            text = (page.get("text") or "").strip()
            if text:
                parts.append(f"[Page {page.get('page_number')}]\n{text}")
    elif "paragraphs" in extraction_result:
        parts.extend(p for p in extraction_result.get("paragraphs", []) if p)
        for table in extraction_result.get("tables", []):
            for row in table.get("rows", []):
                cells = [c for c in row if c]
                if cells:
                    parts.append(" | ".join(cells))
    elif "sheets" in extraction_result:
        for sheet in extraction_result["sheets"]:
            rows = sheet.get("rows", [])
            if rows:
                parts.append(f"[Sheet: {sheet.get('sheet_name')}]")
                for row in rows:
                    cells = [c for c in row if c]
                    if cells:
                        parts.append(" | ".join(cells))
    elif "slides" in extraction_result:
        for slide in extraction_result["slides"]:
            text = (slide.get("text") or "").strip()
            if text:
                parts.append(f"[Slide {slide.get('slide_number')}]\n{text}")

    return "\n\n".join(parts)


class MetadataEnrichmentService:
    """Orchestrates extraction, quality gating, AI generation, validation, and persistence."""

    def __init__(
        self,
        *,
        doc_repo: DocumentRepository,
        storage_repo: StorageRepository,
        enrichment_repo: EnrichmentRepository,
        llm_provider: LLMProvider,
        settings: LLMSettings,
        local_upload_dir: Path | None = None,
    ):
        self._doc_repo = doc_repo
        self._storage_repo = storage_repo
        self._enrichment_repo = enrichment_repo
        self._llm_provider = llm_provider
        self._settings = settings
        self._local_upload_dir = local_upload_dir

    def _load_version_bytes(self, storage_bucket: str, storage_path: str, stored_filename: str) -> bytes:
        try:
            return self._storage_repo.download_object(storage_bucket, storage_path)
        except Exception:
            if self._local_upload_dir is not None:
                local_path = self._local_upload_dir / Path(stored_filename).name
                if local_path.is_file():
                    return local_path.read_bytes()
            raise

    def enrich_document(
        self,
        document_id: UUID,
        *,
        actor_id: UUID | None = None,
        allow_retry: bool = False,
    ) -> DocumentEnrichmentRecord:
        """Run the AI metadata enrichment pipeline for the document's current version."""
        document = self._doc_repo.get_document(document_id)
        if document is None:
            raise LookupError(f"Document not found: {document_id}")

        version = self._doc_repo.get_current_version(document_id)
        if version is None:
            raise LookupError(f"No current version found for document: {document_id}")

        existing = self._enrichment_repo.get_latest_for_version(version.id)
        if existing is not None:
            if existing.status != EnrichmentStatus.FAILED:
                raise DuplicateEnrichmentError(
                    f"Enrichment already exists with status '{existing.status.value}' "
                    f"for version {version.id}"
                )
            if not allow_retry:
                raise DuplicateEnrichmentError(
                    "Previous enrichment failed; use the retry endpoint to re-run."
                )
        elif allow_retry:
            raise LookupError(f"No failed enrichment found to retry for document: {document_id}")

        enrichment = self._enrichment_repo.create_enrichment(
            DocumentEnrichmentRecord(
                document_id=document.id,
                document_version_id=version.id,
                status=EnrichmentStatus.PROCESSING,
                provider=self._llm_provider.provider_name,
                model=self._llm_provider.model_name,
            )
        )

        try:
            raw_bytes = self._load_version_bytes(
                version.storage_bucket, version.storage_path, version.stored_filename
            )
            with TemporaryDirectory() as tmp_dir:
                safe_name = Path(version.stored_filename).name
                temp_path = Path(tmp_dir) / safe_name
                temp_path.write_bytes(raw_bytes)
                extraction = extract_document_content(temp_path)

            assessment = assess_extraction_quality(
                extraction,
                min_quality_pct=self._settings.llm_min_extraction_quality,
                min_characters=self._settings.llm_min_characters,
            )
            if not assessment.is_sufficient_for_ai:
                return self._enrichment_repo.save_enrichment_result(
                    enrichment.id,
                    status=EnrichmentStatus.SKIPPED_LOW_QUALITY,
                    error_message=assessment.reason,
                    actor_id=actor_id,
                )

            plain_text = flatten_extracted_text(extraction)
            context = {
                "document_id": str(document.id),
                "version_number": version.version_number,
                "original_filename": version.original_filename,
                "file_format": version.file_format,
                "page_count": extraction.get("total_pages"),
                "extraction_quality_percentage": assessment.quality_percentage,
            }
            generation = self._llm_provider.generate_structured_metadata(
                plain_text, document_context=context
            )

            return self._enrichment_repo.save_enrichment_result(
                enrichment.id,
                status=EnrichmentStatus.COMPLETED,
                metadata=generation.parsed_metadata,
                token_usage=generation.token_usage,
                latency_ms=generation.latency_ms,
                actor_id=actor_id,
            )
        except Exception as exc:
            self._enrichment_repo.save_enrichment_result(
                enrichment.id,
                status=EnrichmentStatus.FAILED,
                error_message=f"{type(exc).__name__}: {str(exc)}"[:1000],
                actor_id=actor_id,
            )
            raise
