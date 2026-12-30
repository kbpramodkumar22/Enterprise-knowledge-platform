from io import BytesIO
from unittest.mock import MagicMock
from uuid import uuid4

import fitz
import pytest
from pydantic import ValidationError

from app.core.auth import AuthenticatedUser
from app.repositories.project_closure_repository import (
    ConcurrentRunModificationError,
    ProjectClosureAuthorizationError,
    SupabaseProjectClosureRepository,
)
from app.schemas.ai_enrichment import (
    AIMetadataOutput,
    ConfidenceScores,
    DocumentEnrichmentRecord,
    EnrichmentStatus,
    SensitivitySuggestion,
)
from app.schemas.persistence import (
    DocumentRecord,
    DocumentVersionRecord,
    ReviewStatus,
    SupportedFileFormat,
)
from app.schemas.project_closure import (
    AgentActionType,
    ClosureRunStatus,
    PackageReviewStatus,
    ProjectKnowledgePackageRecord,
)
from app.services.agent_tools import (
    ToolAuthorizationError,
    ToolExecutionContext,
    extract_document_text,
    find_duplicate_knowledge,
    list_project_documents,
    read_enrichment_metadata,
)


def _make_pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    buf = BytesIO()
    doc.save(buf)
    doc.close()
    return buf.getvalue()


def _make_mock_supabase_client():
    client = MagicMock()
    return client


def test_tool_execution_context_rejects_invalid_identities_and_prevents_escalation():
    with pytest.raises(ValidationError):
        ToolExecutionContext(
            authenticated_user_id=uuid4(),
            authenticated_user_role="superadmin",
        )

    with pytest.raises(ValidationError, match="nil UUID"):
        ToolExecutionContext(
            authenticated_user_id=uuid4().int and __import__("uuid").UUID(int=0),
            authenticated_user_role="contributor",
        )

    viewer_user = AuthenticatedUser(
        user_id=uuid4(),
        email="viewer@siemens.example",
        app_metadata={"role": "viewer"},
    )
    # Even if caller requests contributor actions, intersection with role defaults denies them
    ctx = ToolExecutionContext.from_authenticated_user(
        viewer_user,
        permitted_actions={
            AgentActionType.LIST_PROJECT_DOCUMENTS,
            AgentActionType.FIND_DUPLICATE_KNOWLEDGE,
        },
    )
    assert ctx.authenticated_user_role == "viewer"
    assert AgentActionType.LIST_PROJECT_DOCUMENTS not in ctx.permitted_actions
    assert AgentActionType.FIND_DUPLICATE_KNOWLEDGE in ctx.permitted_actions


def test_list_extract_and_enrichment_tools_enforce_contributor_and_approver_boundaries():
    alice_id = uuid4()
    bob_id = uuid4()
    approver_id = uuid4()
    run_id = uuid4()

    alice_draft = DocumentRecord(
        id=uuid4(),
        title="Alice Private Draft",
        uploader_id=alice_id,
        document_owner_id=alice_id,
        review_status=ReviewStatus.PENDING_REVIEW,
    )
    bob_draft = DocumentRecord(
        id=uuid4(),
        title="Bob Private Draft",
        uploader_id=bob_id,
        document_owner_id=bob_id,
        review_status=ReviewStatus.PENDING_REVIEW,
    )
    bob_in_review = DocumentRecord(
        id=uuid4(),
        title="Bob In Review Spec",
        uploader_id=bob_id,
        document_owner_id=bob_id,
        review_status=ReviewStatus.IN_REVIEW,
    )
    rejected_doc = DocumentRecord(
        id=uuid4(),
        title="Rejected Commissioning Report",
        uploader_id=bob_id,
        document_owner_id=bob_id,
        review_status=ReviewStatus.REJECTED,
        review_notes="Missing relay calibration table",
    )
    approved_doc = DocumentRecord(
        id=uuid4(),
        title="Approved IEC 61850 Standard",
        uploader_id=bob_id,
        document_owner_id=bob_id,
        review_status=ReviewStatus.APPROVED,
    )
    all_docs = [alice_draft, bob_draft, bob_in_review, rejected_doc, approved_doc]
    docs_by_id = {d.id: d for d in all_docs}

    doc_repo = MagicMock()
    doc_repo.list_documents.return_value = all_docs
    doc_repo.list_approved_documents.return_value = [approved_doc]
    doc_repo.get_document.side_effect = lambda doc_id: docs_by_id.get(doc_id)

    alice_ver = DocumentVersionRecord(
        document_id=alice_draft.id,
        version_number=1,
        original_filename="alice-draft.pdf",
        stored_filename="alice.pdf",
        storage_path="docs/alice.pdf",
        file_format=SupportedFileFormat.PDF,
        size_bytes=1024,
        sha256_checksum="a" * 64,
    )
    doc_repo.get_current_version.return_value = alice_ver

    storage_repo = MagicMock()
    storage_repo.download_file.return_value = _make_pdf_bytes(
        "Substation relay protection commissioning lesson learned and GOOSE latency verification."
    )

    enrichment_repo = MagicMock()
    enrichment_repo.get_latest_for_document.return_value = DocumentEnrichmentRecord(
        document_id=alice_draft.id,
        document_version_id=alice_ver.id,
        status=EnrichmentStatus.COMPLETED,
        provider="gemini",
        model="gemini-2.5-flash",
        metadata=AIMetadataOutput(
            title="Alice Private Draft",
            short_summary="Commissioning draft summary for substation protection.",
            detailed_summary="Detailed commissioning draft summary covering relay configuration.",
            document_type="Technical Spec",
            primary_category="Grid Automation",
            sensitivity_suggestion=SensitivitySuggestion.INTERNAL,
            confidence_scores=ConfidenceScores(overall=0.92),
        ),
    )

    closure_repo = MagicMock()

    alice_ctx = ToolExecutionContext.from_authenticated_user(
        AuthenticatedUser(
            user_id=alice_id,
            email="alice@siemens.example",
            app_metadata={"role": "contributor"},
        ),
        run_id=run_id,
    )
    approver_ctx = ToolExecutionContext.from_authenticated_user(
        AuthenticatedUser(
            user_id=approver_id,
            email="approver@siemens.example",
            app_metadata={"role": "approver"},
        ),
        run_id=run_id,
    )
    viewer_ctx = ToolExecutionContext.from_authenticated_user(
        AuthenticatedUser(
            user_id=uuid4(),
            email="viewer@siemens.example",
            app_metadata={"role": "viewer"},
        ),
        run_id=run_id,
    )

    # Contributor sees own draft + approved only
    c_list = list_project_documents(alice_ctx, doc_repo, closure_repo=closure_repo)
    assert c_list.ok is True
    assert {d["document_id"] for d in c_list.data["documents"]} == {
        str(alice_draft.id),
        str(approved_doc.id),
    }

    # Contributor can extract & read enrichment on own draft, blocked on Bob's draft
    extract_res = extract_document_text(
        alice_ctx, doc_repo, storage_repo, document_id=alice_draft.id, closure_repo=closure_repo
    )
    assert extract_res.ok is True
    assert "GOOSE latency" in extract_res.data["text"]
    assert len(extract_res.evidence_refs) == 1

    enrich_res = read_enrichment_metadata(
        alice_ctx, doc_repo, enrichment_repo, document_id=alice_draft.id, closure_repo=closure_repo
    )
    assert enrich_res.ok is True
    assert enrich_res.data["provider"] == "gemini"

    with pytest.raises(ToolAuthorizationError):
        extract_document_text(
            alice_ctx, doc_repo, storage_repo, document_id=bob_draft.id, closure_repo=closure_repo
        )
    with pytest.raises(ToolAuthorizationError):
        read_enrichment_metadata(
            alice_ctx, doc_repo, enrichment_repo, document_id=bob_draft.id, closure_repo=closure_repo
        )

    # Approver sees in_review, rejected, approved; blocked from Bob's private pending_review draft
    a_list = list_project_documents(approver_ctx, doc_repo, closure_repo=closure_repo)
    assert {d["document_id"] for d in a_list.data["documents"]} == {
        str(bob_in_review.id),
        str(rejected_doc.id),
        str(approved_doc.id),
    }
    with pytest.raises(ToolAuthorizationError):
        extract_document_text(
            approver_ctx, doc_repo, storage_repo, document_id=bob_draft.id, closure_repo=closure_repo
        )

    # Viewer is blocked from list_project_documents, extract_document_text, read_enrichment_metadata
    with pytest.raises(ToolAuthorizationError):
        list_project_documents(viewer_ctx, doc_repo, closure_repo=closure_repo)
    with pytest.raises(ToolAuthorizationError):
        extract_document_text(
            viewer_ctx, doc_repo, storage_repo, document_id=approved_doc.id, closure_repo=closure_repo
        )
    with pytest.raises(ToolAuthorizationError):
        read_enrichment_metadata(
            viewer_ctx, doc_repo, enrichment_repo, document_id=approved_doc.id, closure_repo=closure_repo
        )

    assert closure_repo.append_audit_log.call_count >= 6


def test_find_duplicate_knowledge_excludes_rejected_and_private_for_viewer():
    viewer_ctx = ToolExecutionContext.from_authenticated_user(
        AuthenticatedUser(
            user_id=uuid4(),
            email="viewer@siemens.example",
            app_metadata={"role": "viewer"},
        ),
        run_id=uuid4(),
    )

    published_pkg = ProjectKnowledgePackageRecord(
        closure_run_id=uuid4(),
        title="IEC 61850 Protection Lessons",
        executive_summary="Approved and published substation protection lessons.",
        review_status=PackageReviewStatus.PUBLISHED,
        submitted_by=uuid4(),
        reviewed_by=uuid4(),
        reviewed_at="2026-12-30T10:00:00Z",
        published_by=uuid4(),
        published_at="2026-12-30T10:05:00Z",
    )
    approved_doc = DocumentRecord(
        id=uuid4(),
        title="IEC 61850 Approved Guide",
        review_status=ReviewStatus.APPROVED,
    )
    rejected_doc = DocumentRecord(
        id=uuid4(),
        title="IEC 61850 Rejected Draft",
        review_status=ReviewStatus.REJECTED,
        review_notes="Invalid",
    )

    closure_repo = MagicMock()
    closure_repo.list_published_packages.return_value = [published_pkg]
    doc_repo = MagicMock()
    doc_repo.list_approved_documents.return_value = [approved_doc]
    doc_repo.list_documents.return_value = [approved_doc, rejected_doc]

    res = find_duplicate_knowledge(
        viewer_ctx,
        closure_repo,
        doc_repo,
        topic_or_title="IEC 61850",
        keywords=["substation"],
    )
    assert res.ok is True
    matched_ids = {m["id"] for m in res.data["matches"]}
    assert str(published_pkg.id) in matched_ids
    assert str(approved_doc.id) in matched_ids
    assert str(rejected_doc.id) not in matched_ids
    doc_repo.list_documents.assert_not_called()


def test_repository_idempotency_optimistic_locking_checkpoints_and_rbac():
    client = _make_mock_supabase_client()
    repo = SupabaseProjectClosureRepository(client)

    existing_run = {
        "id": str(uuid4()),
        "source_system": "simulated",
        "external_event_id": "evt-100",
        "idempotency_key": "idem-12345678",
        "status": ClosureRunStatus.PENDING_APPROVAL.value,
        "triggered_by": str(uuid4()),
        "version": 1,
    }

    # Idempotent create returns existing run without inserting
    table_mock = MagicMock()
    client.table.return_value = table_mock
    table_mock.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [
        existing_run
    ]
    run, created = repo.create_run_idempotent(
        {
            "source_system": "simulated",
            "external_event_id": "evt-100",
            "idempotency_key": "idem-12345678",
        }
    )
    assert created is False
    assert run["id"] == existing_run["id"]

    # Optimistic locking conflict raises ConcurrentRunModificationError
    table_mock.update.return_value.eq.return_value.eq.return_value.execute.return_value.data = []
    with pytest.raises(ConcurrentRunModificationError):
        repo.update_run_state(
            uuid4(),
            expected_version=1,
            status=ClosureRunStatus.EXTRACTING_KNOWLEDGE,
            current_node="synthesizer",
            iteration_count=2,
            attempt_count=1,
        )

    # Repository RBAC: viewer blocked from non-published run and audit logs
    with pytest.raises(ProjectClosureAuthorizationError):
        repo.get_run_for_user(
            uuid4(),
            user_id=uuid4(),
            product_role="viewer",
        )
    with pytest.raises(ProjectClosureAuthorizationError):
        repo.list_audit_logs_for_user(
            uuid4(),
            user_id=uuid4(),
            product_role="viewer",
        )


def test_repository_package_governance_enforces_separation_of_duties():
    client = _make_mock_supabase_client()
    repo = SupabaseProjectClosureRepository(client)

    submitter_id = uuid4()
    pkg = ProjectKnowledgePackageRecord(
        id=uuid4(),
        closure_run_id=uuid4(),
        title="Grid Closure Knowledge",
        executive_summary="Summary of project closure lessons.",
        review_status=PackageReviewStatus.PENDING_APPROVAL,
        submitted_by=submitter_id,
    )
    repo.get_package = MagicMock(return_value=pkg)

    # Contributor cannot approve
    with pytest.raises(ProjectClosureAuthorizationError):
        repo.transition_package_review_status(
            pkg.id,
            target_status=PackageReviewStatus.APPROVED,
            acting_user_id=uuid4(),
            acting_user_role="contributor",
        )

    # Submitter with approver role cannot self-approve
    with pytest.raises(ProjectClosureAuthorizationError, match="Separation of duties"):
        repo.transition_package_review_status(
            pkg.id,
            target_status=PackageReviewStatus.APPROVED,
            acting_user_id=submitter_id,
            acting_user_role="approver",
        )
