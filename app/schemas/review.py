from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.persistence import AuditLogRecord, DocumentRecord, ReviewStatus


class ReviewSubmissionRequest(BaseModel):
    """Request payload to submit a document for review."""

    notes: str | None = Field(default=None, max_length=2000)


class ReviewDecisionRequest(BaseModel):
    """Request payload to approve or reject a document in review."""

    review_notes: str | None = Field(default=None, max_length=2000)


class ReviewStateResponse(BaseModel):
    """Response representing a document's review state and knowledge eligibility."""

    document_id: UUID
    review_status: ReviewStatus
    is_approved_knowledge: bool
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    review_notes: str | None = None
    uploader_id: UUID | None = None
    document_owner_id: UUID | None = None
    title: str | None = None
    document_type: str | None = None
    department: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @classmethod
    def from_document(cls, doc: DocumentRecord) -> "ReviewStateResponse":
        return cls(
            document_id=doc.id,
            review_status=doc.review_status,
            is_approved_knowledge=(doc.review_status == ReviewStatus.APPROVED),
            reviewed_by=doc.reviewed_by,
            reviewed_at=doc.reviewed_at,
            review_notes=doc.review_notes,
            uploader_id=doc.uploader_id,
            document_owner_id=doc.document_owner_id,
            title=doc.title,
            document_type=doc.document_type,
            department=doc.department,
            created_at=doc.created_at,
            updated_at=doc.updated_at,
        )


class ApprovedDocumentsResponse(BaseModel):
    """Response listing only documents approved as enterprise knowledge."""

    count: int
    documents: list[ReviewStateResponse]


class WorkspaceDocumentsResponse(BaseModel):
    """Role-scoped document listing enforced by backend RBAC."""

    role: str
    count: int
    documents: list[ReviewStateResponse]


class AuditLogsResponse(BaseModel):
    """Role-scoped audit log listing enforced by backend RBAC."""

    role: str
    count: int
    logs: list[AuditLogRecord]
