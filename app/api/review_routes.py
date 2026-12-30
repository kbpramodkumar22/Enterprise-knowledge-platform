from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from app.core.auth import (
    AuthenticatedUser,
    get_current_user,
    require_contributor,
    require_reviewer,
)
from app.core.supabase_client import get_optional_supabase_client
from app.repositories.supabase_document_repository import SupabaseDocumentRepository
from app.schemas.persistence import DocumentRecord, ReviewStatus
from app.schemas.review import (
    ApprovedDocumentsResponse,
    AuditLogsResponse,
    ReviewDecisionRequest,
    ReviewStateResponse,
    ReviewSubmissionRequest,
    WorkspaceDocumentsResponse,
)
from app.services.document_lifecycle_service import (
    InvalidReviewTransitionError,
    UnauthorizedReviewActionError,
    authorize_review_decision,
    validate_review_transition,
)

router = APIRouter(prefix="/documents", tags=["Document Review"])


def get_review_repository() -> SupabaseDocumentRepository:
    """Dependency returning SupabaseDocumentRepository, or 503 if unconfigured."""
    client = get_optional_supabase_client()
    if client is None:
        raise HTTPException(
            status_code=503,
            detail="Supabase persistence is not configured",
        )
    return SupabaseDocumentRepository(client)


def _execute_review_transition(
    repo: SupabaseDocumentRepository,
    *,
    document_id: UUID,
    target_status: ReviewStatus,
    reviewer_id: UUID | None,
    reviewer_email: str | None,
    review_notes: str | None,
) -> ReviewStateResponse:
    document = repo.get_document(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")

    try:
        validate_review_transition(document.review_status, target_status)
        authorize_review_decision(document, target_status, reviewer_id, review_notes)
        updated = repo.transition_review_status_atomic(
            document_id,
            target_status=target_status,
            reviewer_id=reviewer_id,
            reviewer_email=reviewer_email,
            review_notes=review_notes,
        )
    except UnauthorizedReviewActionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except InvalidReviewTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return ReviewStateResponse.from_document(updated)


def _can_access_document(user: AuthenticatedUser, doc: DocumentRecord) -> bool:
    """Enforce role-based document visibility at the backend."""
    if user.is_admin:
        return True
    if doc.review_status == ReviewStatus.APPROVED:
        return True
    if user.is_viewer:
        return False
    is_owner = user.user_id in {doc.uploader_id, doc.document_owner_id}
    if user.is_reviewer:
        return is_owner or doc.review_status in {
            ReviewStatus.IN_REVIEW,
            ReviewStatus.REJECTED,
        }
    return is_owner


@router.get("/approved", response_model=ApprovedDocumentsResponse)
async def list_approved_documents(
    current_user: AuthenticatedUser = Depends(get_current_user),
    repo: SupabaseDocumentRepository = Depends(get_review_repository),
):
    """Return only explicitly approved documents eligible as enterprise knowledge."""
    docs = repo.list_approved_documents()
    items = [ReviewStateResponse.from_document(doc) for doc in docs]
    return ApprovedDocumentsResponse(count=len(items), documents=items)


@router.get("/workspace", response_model=WorkspaceDocumentsResponse)
async def list_workspace_documents(
    current_user: AuthenticatedUser = Depends(get_current_user),
    repo: SupabaseDocumentRepository = Depends(get_review_repository),
):
    """Return documents scoped to the authenticated user's verified role and ownership."""
    if current_user.is_viewer:
        docs = repo.list_approved_documents()
    else:
        docs = [
            doc
            for doc in repo.list_documents()
            if _can_access_document(current_user, doc)
        ]
    items = [ReviewStateResponse.from_document(doc) for doc in docs]
    return WorkspaceDocumentsResponse(
        role=current_user.product_role,
        count=len(items),
        documents=items,
    )


@router.get("/audit-logs", response_model=AuditLogsResponse)
async def list_workspace_audit_logs(
    current_user: AuthenticatedUser = Depends(get_current_user),
    repo: SupabaseDocumentRepository = Depends(get_review_repository),
):
    """Return governance audit logs scoped to the authenticated user's role."""
    if current_user.is_viewer:
        raise HTTPException(
            status_code=403,
            detail="Viewers cannot access governance audit history",
        )
    accessible_ids = {
        doc.id
        for doc in repo.list_documents()
        if _can_access_document(current_user, doc)
    }
    logs = [
        entry
        for entry in repo.list_recent_audit_logs()
        if entry.document_id in accessible_ids
    ]
    return AuditLogsResponse(
        role=current_user.product_role,
        count=len(logs),
        logs=logs,
    )


@router.get("/{document_id}/review", response_model=ReviewStateResponse)
async def get_document_review_state(
    document_id: UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    repo: SupabaseDocumentRepository = Depends(get_review_repository),
):
    """Return current review state and knowledge-eligibility status for a document."""
    document = repo.get_document(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if not _can_access_document(current_user, document) and not current_user.is_reviewer:
        raise HTTPException(
            status_code=403,
            detail="You are not authorized to access this document",
        )
    return ReviewStateResponse.from_document(document)


@router.post("/{document_id}/submit-review", response_model=ReviewStateResponse)
async def submit_document_for_review(
    document_id: UUID,
    payload: ReviewSubmissionRequest | None = None,
    current_user: AuthenticatedUser = Depends(require_contributor),
    repo: SupabaseDocumentRepository = Depends(get_review_repository),
):
    """Submit a pending or rejected document into the review queue."""
    document = repo.get_document(document_id)
    if document is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if not current_user.is_admin and current_user.user_id not in {
        document.uploader_id,
        document.document_owner_id,
    }:
        raise HTTPException(
            status_code=403,
            detail="Only the document uploader or owner can submit this document for review",
        )
    req = payload or ReviewSubmissionRequest()
    return _execute_review_transition(
        repo,
        document_id=document_id,
        target_status=ReviewStatus.IN_REVIEW,
        reviewer_id=current_user.user_id,
        reviewer_email=current_user.email,
        review_notes=req.notes,
    )


@router.post("/{document_id}/approve", response_model=ReviewStateResponse)
async def approve_document(
    document_id: UUID,
    payload: ReviewDecisionRequest | None = None,
    reviewer: AuthenticatedUser = Depends(require_reviewer),
    repo: SupabaseDocumentRepository = Depends(get_review_repository),
):
    """Approve a document currently in review (requires reviewer role and separation of duties)."""
    req = payload or ReviewDecisionRequest()
    return _execute_review_transition(
        repo,
        document_id=document_id,
        target_status=ReviewStatus.APPROVED,
        reviewer_id=reviewer.user_id,
        reviewer_email=reviewer.email,
        review_notes=req.review_notes,
    )


@router.post("/{document_id}/reject", response_model=ReviewStateResponse)
async def reject_document(
    document_id: UUID,
    payload: ReviewDecisionRequest,
    reviewer: AuthenticatedUser = Depends(require_reviewer),
    repo: SupabaseDocumentRepository = Depends(get_review_repository),
):
    """Reject a document currently in review (requires reviewer role, comments, and separation of duties)."""
    return _execute_review_transition(
        repo,
        document_id=document_id,
        target_status=ReviewStatus.REJECTED,
        reviewer_id=reviewer.user_id,
        reviewer_email=reviewer.email,
        review_notes=payload.review_notes,
    )
