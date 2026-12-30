from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.auth import AuthenticatedUser
from app.repositories.base import DocumentRepository, StorageRepository
from app.repositories.enrichment_repository import EnrichmentRepository
from app.repositories.project_closure_repository import ProjectClosureRepository
from app.schemas.persistence import DocumentRecord, ReviewStatus
from app.schemas.project_closure import (
    AgentActionType,
    EvidenceReference,
    ProjectClosureAuditRecord,
)
from app.services.enrichment_service import (
    assess_extraction_quality,
    flatten_extracted_text,
)
from app.services.extraction_service import extract_document_content

VALID_PRODUCT_ROLES = frozenset({"contributor", "approver", "viewer"})

DEFAULT_ACTIONS_BY_ROLE: dict[str, frozenset[AgentActionType]] = {
    "contributor": frozenset(
        {
            AgentActionType.LIST_PROJECT_DOCUMENTS,
            AgentActionType.EXTRACT_DOCUMENT_TEXT,
            AgentActionType.READ_ENRICHMENT_METADATA,
            AgentActionType.FIND_DUPLICATE_KNOWLEDGE,
            AgentActionType.SYNTHESIZE_LESSONS,
            AgentActionType.EVALUATE_QUALITY,
            AgentActionType.REQUEST_MISSING_INFO,
            AgentActionType.ROUTE_FOR_APPROVAL,
        }
    ),
    "approver": frozenset(
        {
            AgentActionType.LIST_PROJECT_DOCUMENTS,
            AgentActionType.EXTRACT_DOCUMENT_TEXT,
            AgentActionType.READ_ENRICHMENT_METADATA,
            AgentActionType.FIND_DUPLICATE_KNOWLEDGE,
            AgentActionType.EVALUATE_QUALITY,
            AgentActionType.ESCALATE_TO_GOVERNANCE,
        }
    ),
    "viewer": frozenset(
        {
            AgentActionType.FIND_DUPLICATE_KNOWLEDGE,
        }
    ),
}


class ToolAuthorizationError(PermissionError):
    """Raised when a user or agent context lacks permission for a tool or resource."""


class ToolExecutionContext(BaseModel):
    """
    Immutable execution context separating verified human identity, agent run identity,
    and explicit bounded tool permissions.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    authenticated_user_id: UUID
    authenticated_user_role: str
    is_admin: bool = False
    is_reviewer: bool = False
    is_viewer: bool = True
    can_contribute: bool = False
    agent_execution_id: UUID = Field(default_factory=uuid4)
    run_id: UUID | None = None
    permitted_actions: frozenset[AgentActionType] = Field(default_factory=frozenset)

    @field_validator("authenticated_user_id")
    @classmethod
    def _reject_nil_uuid(cls, value: UUID) -> UUID:
        if value == UUID(int=0):
            raise ValueError("authenticated_user_id cannot be nil UUID")
        return value

    @field_validator("authenticated_user_role")
    @classmethod
    def _validate_role(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in VALID_PRODUCT_ROLES:
            raise ValueError(f"Unsupported authenticated_user_role: {value}")
        return normalized

    @classmethod
    def from_authenticated_user(
        cls,
        user: AuthenticatedUser,
        *,
        run_id: UUID | None = None,
        agent_execution_id: UUID | None = None,
        permitted_actions: set[AgentActionType] | frozenset[AgentActionType] | None = None,
    ) -> "ToolExecutionContext":
        role = user.product_role
        role_defaults = DEFAULT_ACTIONS_BY_ROLE[role]
        effective_actions = (
            role_defaults
            if permitted_actions is None
            else (role_defaults & frozenset(permitted_actions))
        )
        return cls(
            authenticated_user_id=user.user_id,
            authenticated_user_role=role,
            is_admin=user.is_admin,
            is_reviewer=user.is_reviewer,
            is_viewer=user.is_viewer,
            can_contribute=user.can_contribute,
            agent_execution_id=agent_execution_id or uuid4(),
            run_id=run_id,
            permitted_actions=effective_actions,
        )


class ToolResult(BaseModel):
    """Structured output returned by every controlled agent tool."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    tool_name: str
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    evidence_refs: list[EvidenceReference] = Field(default_factory=list)


class ListProjectDocumentsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_ids: list[UUID] | None = Field(default=None, max_length=50)
    department: str | None = Field(default=None, max_length=120)
    limit: int = Field(default=50, ge=1, le=100)


class DocumentIdInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: UUID


class FindDuplicateKnowledgeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic_or_title: str = Field(min_length=2, max_length=240)
    keywords: list[str] = Field(default_factory=list, max_length=20)


def can_access_document_for_context(
    ctx: ToolExecutionContext, doc: DocumentRecord
) -> bool:
    """Enforce role and ownership rules matching backend HTTP RBAC."""
    if ctx.is_admin:
        return True
    if doc.review_status == ReviewStatus.APPROVED:
        return True
    if ctx.is_viewer:
        return False
    is_owner = ctx.authenticated_user_id in {doc.uploader_id, doc.document_owner_id}
    if ctx.is_reviewer:
        return is_owner or doc.review_status in {
            ReviewStatus.IN_REVIEW,
            ReviewStatus.REJECTED,
        }
    return is_owner


def _require_action(ctx: ToolExecutionContext, action: AgentActionType) -> None:
    if action not in ctx.permitted_actions:
        raise ToolAuthorizationError(
            f"Role '{ctx.authenticated_user_role}' is not permitted to execute '{action.value}'"
        )


def _record_tool_audit(
    closure_repo: ProjectClosureRepository | None,
    ctx: ToolExecutionContext,
    *,
    tool_name: str,
    arguments_summary: dict[str, Any],
    decision_summary: str,
    outcome: str,
    evidence_refs: list[EvidenceReference] | None = None,
    error_message: str | None = None,
) -> None:
    if closure_repo is None or ctx.run_id is None:
        return
    closure_repo.append_audit_log(
        ProjectClosureAuditRecord(
            run_id=ctx.run_id,
            actor_user_id=ctx.authenticated_user_id,
            actor_role=ctx.authenticated_user_role,
            agent_execution_id=ctx.agent_execution_id,
            action="tool_executed",
            node_name="tool_executor",
            tool_name=tool_name,
            tool_arguments_summary=arguments_summary,
            decision_summary=decision_summary,
            evidence_refs=evidence_refs or [],
            outcome=outcome,
            error_message=error_message,
        )
    )


def list_project_documents(
    ctx: ToolExecutionContext,
    doc_repo: DocumentRepository,
    *,
    document_ids: list[UUID] | None = None,
    department: str | None = None,
    limit: int = 50,
    closure_repo: ProjectClosureRepository | None = None,
) -> ToolResult:
    """List documents authorized for the current user's role and ownership."""
    validated = ListProjectDocumentsInput(
        document_ids=document_ids, department=department, limit=limit
    )
    try:
        _require_action(ctx, AgentActionType.LIST_PROJECT_DOCUMENTS)
    except ToolAuthorizationError as exc:
        _record_tool_audit(
            closure_repo,
            ctx,
            tool_name="list_project_documents",
            arguments_summary={"limit": validated.limit},
            decision_summary="Denied list_project_documents due to role permissions",
            outcome="denied",
            error_message=str(exc),
        )
        raise

    if ctx.is_viewer:
        candidates = doc_repo.list_approved_documents()
    else:
        candidates = doc_repo.list_documents(limit=validated.limit)

    requested_set = set(validated.document_ids) if validated.document_ids else None
    accessible: list[dict[str, Any]] = []
    for doc in candidates:
        if requested_set is not None and doc.id not in requested_set:
            continue
        if validated.department and doc.department != validated.department:
            continue
        if not can_access_document_for_context(ctx, doc):
            continue
        accessible.append(
            {
                "document_id": str(doc.id),
                "title": doc.title,
                "department": doc.department,
                "review_status": doc.review_status.value,
                "uploader_id": str(doc.uploader_id) if doc.uploader_id else None,
            }
        )

    _record_tool_audit(
        closure_repo,
        ctx,
        tool_name="list_project_documents",
        arguments_summary={
            "requested_count": len(requested_set) if requested_set else 0,
            "department": validated.department,
        },
        decision_summary=f"Listed {len(accessible)} authorized documents",
        outcome="completed",
    )
    return ToolResult(
        ok=True,
        tool_name="list_project_documents",
        data={"count": len(accessible), "documents": accessible},
    )


def extract_document_text(
    ctx: ToolExecutionContext,
    doc_repo: DocumentRepository,
    storage_repo: StorageRepository,
    *,
    document_id: UUID,
    local_upload_dir: Path | None = None,
    closure_repo: ProjectClosureRepository | None = None,
) -> ToolResult:
    """Extract and assess text from an authorized document's current version."""
    validated = DocumentIdInput(document_id=document_id)
    _require_action(ctx, AgentActionType.EXTRACT_DOCUMENT_TEXT)

    doc = doc_repo.get_document(validated.document_id)
    if doc is None:
        _record_tool_audit(
            closure_repo,
            ctx,
            tool_name="extract_document_text",
            arguments_summary={"document_id": str(validated.document_id)},
            decision_summary="Document not found",
            outcome="not_found",
        )
        return ToolResult(
            ok=False,
            tool_name="extract_document_text",
            error="Document not found",
        )

    if not can_access_document_for_context(ctx, doc):
        _record_tool_audit(
            closure_repo,
            ctx,
            tool_name="extract_document_text",
            arguments_summary={"document_id": str(validated.document_id)},
            decision_summary="Denied document text extraction due to ownership/review status",
            outcome="denied",
        )
        raise ToolAuthorizationError(
            "User is not authorized to extract text from this document"
        )

    version = doc_repo.get_current_version(validated.document_id)
    if version is None:
        return ToolResult(
            ok=False,
            tool_name="extract_document_text",
            error="Document has no current version",
        )

    file_bytes: bytes | None = None
    if version.storage_path:
        try:
            file_bytes = storage_repo.download_file(version.storage_path)
        except Exception:
            file_bytes = None

    if file_bytes is None and local_upload_dir and version.stored_filename:
        local_candidate = local_upload_dir / version.stored_filename
        if local_candidate.exists():
            file_bytes = local_candidate.read_bytes()

    if file_bytes is None:
        return ToolResult(
            ok=False,
            tool_name="extract_document_text",
            error="Document binary could not be retrieved from storage",
        )

    suffix = f".{version.file_format.value.lower()}"
    with TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir) / f"{version.id}{suffix}"
        tmp_path.write_bytes(file_bytes)
        extraction_result = extract_document_content(tmp_path)

    text = flatten_extracted_text(extraction_result)
    quality = assess_extraction_quality(extraction_result)
    excerpt = text[:300] if text else "(no extractable text)"
    ref = EvidenceReference(
        document_id=doc.id,
        filename=version.original_filename,
        page_or_section="Full Document",
        excerpt=excerpt,
    )

    _record_tool_audit(
        closure_repo,
        ctx,
        tool_name="extract_document_text",
        arguments_summary={"document_id": str(doc.id), "version_id": str(version.id)},
        decision_summary=f"Extracted {len(text)} chars (sufficient={quality.is_sufficient_for_ai})",
        outcome="completed",
        evidence_refs=[ref],
    )
    return ToolResult(
        ok=True,
        tool_name="extract_document_text",
        data={
            "document_id": str(doc.id),
            "version_id": str(version.id),
            "original_filename": version.original_filename,
            "file_format": version.file_format.value,
            "text": text,
            "quality": quality.model_dump(mode="json"),
        },
        evidence_refs=[ref],
    )


def read_enrichment_metadata(
    ctx: ToolExecutionContext,
    doc_repo: DocumentRepository,
    enrichment_repo: EnrichmentRepository,
    *,
    document_id: UUID,
    closure_repo: ProjectClosureRepository | None = None,
) -> ToolResult:
    """Read AI-generated enrichment metadata for an authorized document (read-only)."""
    validated = DocumentIdInput(document_id=document_id)
    _require_action(ctx, AgentActionType.READ_ENRICHMENT_METADATA)

    doc = doc_repo.get_document(validated.document_id)
    if doc is None:
        return ToolResult(
            ok=False,
            tool_name="read_enrichment_metadata",
            error="Document not found",
        )

    if not can_access_document_for_context(ctx, doc):
        _record_tool_audit(
            closure_repo,
            ctx,
            tool_name="read_enrichment_metadata",
            arguments_summary={"document_id": str(validated.document_id)},
            decision_summary="Denied enrichment metadata read due to ownership/review status",
            outcome="denied",
        )
        raise ToolAuthorizationError(
            "User is not authorized to read enrichment metadata for this document"
        )

    record = enrichment_repo.get_latest_for_document(validated.document_id)
    if record is None:
        return ToolResult(
            ok=False,
            tool_name="read_enrichment_metadata",
            error="No enrichment record found for document",
        )

    _record_tool_audit(
        closure_repo,
        ctx,
        tool_name="read_enrichment_metadata",
        arguments_summary={"document_id": str(doc.id)},
        decision_summary=f"Read enrichment status={record.status.value} provider={record.provider}",
        outcome="completed",
    )
    return ToolResult(
        ok=True,
        tool_name="read_enrichment_metadata",
        data={
            "document_id": str(doc.id),
            "enrichment_id": str(record.id),
            "status": record.status.value,
            "provider": record.provider,
            "model": record.model,
            "metadata": record.metadata.model_dump(mode="json") if record.metadata else None,
        },
    )


def find_duplicate_knowledge(
    ctx: ToolExecutionContext,
    closure_repo: ProjectClosureRepository,
    doc_repo: DocumentRepository,
    *,
    topic_or_title: str,
    keywords: list[str] | None = None,
) -> ToolResult:
    """
    Detect potential duplicate knowledge across published packages and authorized documents.
    Viewers only search published packages and explicitly approved documents.
    """
    validated = FindDuplicateKnowledgeInput(
        topic_or_title=topic_or_title,
        keywords=keywords or [],
    )
    _require_action(ctx, AgentActionType.FIND_DUPLICATE_KNOWLEDGE)

    tokens = {
        t.strip().lower()
        for t in [validated.topic_or_title, *validated.keywords]
        if t and len(t.strip()) >= 2
    }

    matches: list[dict[str, Any]] = []

    for pkg in closure_repo.list_published_packages(limit=50):
        haystack = f"{pkg.title} {pkg.executive_summary}".lower()
        if any(tok in haystack for tok in tokens):
            matches.append(
                {
                    "kind": "published_knowledge_package",
                    "id": str(pkg.id),
                    "title": pkg.title,
                    "review_status": pkg.review_status.value,
                }
            )

    docs = (
        doc_repo.list_approved_documents()
        if ctx.is_viewer
        else doc_repo.list_documents(limit=50)
    )
    for doc in docs:
        if not can_access_document_for_context(ctx, doc):
            continue
        haystack = f"{doc.title or ''} {doc.summary or ''} {' '.join(doc.keywords)}".lower()
        if any(tok in haystack for tok in tokens):
            matches.append(
                {
                    "kind": "document",
                    "id": str(doc.id),
                    "title": doc.title or str(doc.id),
                    "review_status": doc.review_status.value,
                }
            )

    _record_tool_audit(
        closure_repo,
        ctx,
        tool_name="find_duplicate_knowledge",
        arguments_summary={"topic_or_title": validated.topic_or_title},
        decision_summary=f"Found {len(matches)} potential duplicate knowledge items",
        outcome="completed",
    )
    return ToolResult(
        ok=True,
        tool_name="find_duplicate_knowledge",
        data={"match_count": len(matches), "matches": matches},
    )
