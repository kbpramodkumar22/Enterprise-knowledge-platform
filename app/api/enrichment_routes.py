from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from app.core.auth import AuthenticatedUser, get_current_user, require_contributor
from app.core.config import LLMSettings, get_llm_settings
from app.core.supabase_client import get_optional_supabase_client
from app.repositories.enrichment_repository import (
    DuplicateEnrichmentError,
    SupabaseEnrichmentRepository,
)
from app.repositories.supabase_document_repository import SupabaseDocumentRepository
from app.repositories.supabase_storage_repository import SupabaseStorageRepository
from app.schemas.ai_enrichment import (
    EnrichmentMetadataResponse,
    EnrichmentStatusResponse,
    EnrichmentTriggerResponse,
)
from app.services.enrichment_service import MetadataEnrichmentService
from app.services.llm.base import (
    LLMConfigurationError,
    LLMProviderError,
    LLMResponseValidationError,
    LLMTimeoutError,
)
from app.services.llm.factory import get_llm_provider

router = APIRouter(prefix="/documents", tags=["AI Metadata Enrichment"])

LOCAL_UPLOAD_DIR = Path(__file__).resolve().parent.parent.parent / "storage" / "uploads"


def get_enrichment_dependencies() -> tuple[
    SupabaseDocumentRepository,
    SupabaseStorageRepository,
    SupabaseEnrichmentRepository,
    LLMSettings,
]:
    client = get_optional_supabase_client()
    if client is None:
        raise HTTPException(status_code=503, detail="Supabase persistence is not configured")
    return (
        SupabaseDocumentRepository(client),
        SupabaseStorageRepository(client),
        SupabaseEnrichmentRepository(client),
        get_llm_settings(),
    )


def _authorize_enrichment_access(
    doc_repo: SupabaseDocumentRepository,
    document_id: UUID,
    user: AuthenticatedUser,
    *,
    read_only: bool = False,
) -> None:
    document = doc_repo.get_document(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    if read_only and user.is_viewer and document.review_status.value == "approved":
        return

    if user.is_viewer:
        raise HTTPException(
            status_code=403,
            detail="Viewers can only access metadata for approved documents",
        )

    is_owner_or_uploader = user.user_id in {document.uploader_id, document.document_owner_id}
    if not (is_owner_or_uploader or user.is_reviewer):
        raise HTTPException(
            status_code=403,
            detail="Only the document owner, uploader, or an authorized reviewer can access or trigger enrichment",
        )


def _run_enrichment_request(
    *,
    document_id: UUID,
    user: AuthenticatedUser,
    deps: tuple[
        SupabaseDocumentRepository,
        SupabaseStorageRepository,
        SupabaseEnrichmentRepository,
        LLMSettings,
    ],
    allow_retry: bool,
    background_tasks: BackgroundTasks | None = None,
    async_mode: bool = False,
) -> EnrichmentTriggerResponse:
    doc_repo, storage_repo, enrichment_repo, settings = deps
    _authorize_enrichment_access(doc_repo, document_id, user)

    try:
        provider = get_llm_provider(settings)
    except LLMConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    service = MetadataEnrichmentService(
        doc_repo=doc_repo,
        storage_repo=storage_repo,
        enrichment_repo=enrichment_repo,
        llm_provider=provider,
        settings=settings,
        local_upload_dir=LOCAL_UPLOAD_DIR,
    )

    if async_mode and background_tasks is not None:
        version = doc_repo.get_current_version(document_id)
        if version is None:
            raise HTTPException(status_code=404, detail="No current version found for document")
        existing = enrichment_repo.get_latest_for_version(version.id)
        if existing is not None and (
            existing.status.value != "failed" or not allow_retry
        ):
            raise HTTPException(status_code=409, detail="Enrichment already exists for this version")
        background_tasks.add_task(
            service.enrich_document,
            document_id,
            actor_id=user.user_id,
            allow_retry=allow_retry,
        )
        return EnrichmentTriggerResponse(
            document_id=document_id,
            document_version_id=version.id,
            enrichment_id=version.id,
            status="queued",
            provider=provider.provider_name,
            model=provider.model_name,
            message="AI metadata enrichment queued in background",
        )

    try:
        record = service.enrich_document(
            document_id,
            actor_id=user.user_id,
            allow_retry=allow_retry,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateEnrichmentError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except LLMTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except LLMResponseValidationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except LLMProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    low_conf = bool(
        record.metadata is not None
        and record.metadata.confidence_scores.overall < settings.llm_min_confidence
    )
    return EnrichmentTriggerResponse(
        document_id=record.document_id,
        document_version_id=record.document_version_id,
        enrichment_id=record.id,
        status=record.status,
        provider=record.provider,
        model=record.model,
        low_confidence_warning=low_conf,
        message=record.error_message or f"Enrichment {record.status.value}",
    )


@router.post("/{document_id}/enrich", response_model=EnrichmentTriggerResponse)
async def trigger_document_enrichment(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    async_mode: bool = Query(default=False),
    current_user: AuthenticatedUser = Depends(require_contributor),
    deps=Depends(get_enrichment_dependencies),
):
    """Trigger AI metadata enrichment for the current version of a document."""
    return _run_enrichment_request(
        document_id=document_id,
        user=current_user,
        deps=deps,
        allow_retry=False,
        background_tasks=background_tasks,
        async_mode=async_mode,
    )


@router.post("/{document_id}/enrich/retry", response_model=EnrichmentTriggerResponse)
async def retry_document_enrichment(
    document_id: UUID,
    current_user: AuthenticatedUser = Depends(require_contributor),
    deps=Depends(get_enrichment_dependencies),
):
    """Safely retry a failed AI metadata enrichment run."""
    return _run_enrichment_request(
        document_id=document_id,
        user=current_user,
        deps=deps,
        allow_retry=True,
    )


@router.get("/{document_id}/enrichment-status", response_model=EnrichmentStatusResponse)
async def get_enrichment_status(
    document_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    deps=Depends(get_enrichment_dependencies),
):
    """Check the latest AI metadata enrichment status for a document."""
    doc_repo, _, enrichment_repo, _ = deps
    _authorize_enrichment_access(doc_repo, document_id, current_user, read_only=True)
    record = enrichment_repo.get_latest_for_document(document_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No enrichment record found for document")

    return EnrichmentStatusResponse(
        document_id=record.document_id,
        document_version_id=record.document_version_id,
        enrichment_id=record.id,
        status=record.status,
        provider=record.provider,
        model=record.model,
        extraction_quality_percentage=record.extraction_quality_percentage,
        error_message=record.error_message,
        updated_at=record.updated_at,
    )


@router.get("/{document_id}/metadata", response_model=EnrichmentMetadataResponse)
async def get_enriched_metadata(
    document_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    deps=Depends(get_enrichment_dependencies),
):
    """Retrieve generated AI metadata for a document."""
    doc_repo, _, enrichment_repo, settings = deps
    _authorize_enrichment_access(doc_repo, document_id, current_user, read_only=True)
    record = enrichment_repo.get_latest_for_document(document_id)
    if record is None:
        raise HTTPException(status_code=404, detail="No enrichment record found for document")

    low_conf = bool(
        record.metadata is not None
        and record.metadata.confidence_scores.overall < settings.llm_min_confidence
    )
    return EnrichmentMetadataResponse(
        document_id=record.document_id,
        document_version_id=record.document_version_id,
        enrichment_id=record.id,
        status=record.status,
        provider=record.provider,
        model=record.model,
        extraction_quality_percentage=record.extraction_quality_percentage,
        low_confidence_warning=low_conf,
        metadata=record.metadata,
        token_usage=record.token_usage,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )
