from datetime import datetime, timezone
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class DocumentMetadata(BaseModel):
    """
    Standard metadata structure for enterprise documents.
    """

    # System-generated fields
    document_id: UUID = Field(default_factory=uuid4)
    upload_date: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    # AI-generated fields
    title: str | None = None
    document_type: str | None = None
    subject: str | None = None
    summary: str | None = None
    keywords: list[str] = Field(default_factory=list)
    language: str | None = None

    # User or governance-controlled fields
    department: str | None = None
    document_owner: str | None = None
    document_status: str = "pending_review"

    # Document properties
    file_format: str
    page_count: int | None = Field(default=None, ge=0)
