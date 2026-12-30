from contextlib import nullcontext
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from app.api.review_routes import get_review_repository
from app.core.auth import AuthenticatedUser, get_current_user
from app.main import app
from app.repositories.base import DocumentRepository
from app.repositories.supabase_document_repository import SupabaseDocumentRepository
from app.schemas.persistence import AuditAction, DocumentRecord, ReviewStatus
from app.services.document_lifecycle_service import (
    DocumentLifecycleService,
    InvalidReviewTransitionError,
    UnauthorizedReviewActionError,
    is_approved_knowledge,
    validate_review_transition,
)


def _make_mock_repo(doc: DocumentRecord | None = None) -> MagicMock:
    repo = MagicMock(spec=DocumentRepository)
    repo.transaction.side_effect = lambda: nullcontext()
    repo.get_document.return_value = doc
    return repo


# --- State machine & knowledge eligibility unit tests ---

@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ReviewStatus.PENDING_REVIEW, ReviewStatus.IN_REVIEW),
        (ReviewStatus.IN_REVIEW, ReviewStatus.APPROVED),
        (ReviewStatus.IN_REVIEW, ReviewStatus.REJECTED),
        (ReviewStatus.REJECTED, ReviewStatus.IN_REVIEW),
        (ReviewStatus.APPROVED, ReviewStatus.ARCHIVED),
    ],
)
def test_valid_review_transitions(current, target):
    validate_review_transition(current, target)


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (ReviewStatus.PENDING_REVIEW, ReviewStatus.APPROVED),
        (ReviewStatus.PENDING_REVIEW, ReviewStatus.REJECTED),
        (ReviewStatus.APPROVED, ReviewStatus.REJECTED),
        (ReviewStatus.REJECTED, ReviewStatus.APPROVED),
        (ReviewStatus.ARCHIVED, ReviewStatus.IN_REVIEW),
    ],
)
def test_invalid_review_transitions_raise(current, target):
    with pytest.raises(InvalidReviewTransitionError):
        validate_review_transition(current, target)


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (ReviewStatus.PENDING_REVIEW, False),
        (ReviewStatus.IN_REVIEW, False),
        (ReviewStatus.REJECTED, False),
        (ReviewStatus.ARCHIVED, False),
        (ReviewStatus.APPROVED, True),
    ],
)
def test_is_approved_knowledge_only_true_for_approved(status, expected):
    doc = DocumentRecord(review_status=status)
    assert is_approved_knowledge(doc) is expected


# --- Service-level authorization, attribution, and audit tests ---

def test_lifecycle_service_submit_and_approve_preserves_attribution():
    uploader_id = uuid4()
    owner_id = uuid4()
    reviewer_id = uuid4()
    doc_id = uuid4()

    pending_doc = DocumentRecord(
        id=doc_id,
        uploader_id=uploader_id,
        document_owner_id=owner_id,
        review_status=ReviewStatus.PENDING_REVIEW,
    )
    in_review_doc = pending_doc.model_copy(update={"review_status": ReviewStatus.IN_REVIEW})
    approved_doc = in_review_doc.model_copy(
        update={
            "review_status": ReviewStatus.APPROVED,
            "reviewed_by": reviewer_id,
            "reviewed_at": datetime.now(timezone.utc),
            "review_notes": "Verified",
        }
    )

    repo = _make_mock_repo(pending_doc)
    repo.update_review_status.return_value = in_review_doc
    service = DocumentLifecycleService(repo)

    submitted = service.submit_for_review(doc_id, submitted_by=uploader_id, notes="Ready")
    assert submitted.review_status == ReviewStatus.IN_REVIEW
    assert submitted.uploader_id == uploader_id
    assert submitted.document_owner_id == owner_id
    assert repo.append_audit_log.call_args.args[0].action == AuditAction.REVIEW_UPDATED

    repo.get_document.return_value = in_review_doc
    repo.update_review_status.return_value = approved_doc
    approved = service.approve_document(doc_id, reviewer_id=reviewer_id, review_notes="Verified")
    assert approved.review_status == ReviewStatus.APPROVED
    assert approved.reviewed_by == reviewer_id
    assert approved.uploader_id == uploader_id
    assert approved.document_owner_id == owner_id


def test_lifecycle_service_blocks_self_approval_and_missing_reviewer():
    uploader_id = uuid4()
    owner_id = uuid4()
    doc = DocumentRecord(
        uploader_id=uploader_id,
        document_owner_id=owner_id,
        review_status=ReviewStatus.IN_REVIEW,
    )
    repo = _make_mock_repo(doc)
    service = DocumentLifecycleService(repo)

    with pytest.raises(UnauthorizedReviewActionError, match="Reviewer identity is required"):
        service.approve_document(doc.id, reviewer_id=None)

    with pytest.raises(UnauthorizedReviewActionError, match="cannot approve or reject"):
        service.approve_document(doc.id, reviewer_id=uploader_id)

    with pytest.raises(UnauthorizedReviewActionError, match="cannot approve or reject"):
        service.reject_document(doc.id, reviewer_id=owner_id, review_notes="Self reject")


def test_lifecycle_service_reject_requires_comments():
    doc = DocumentRecord(uploader_id=uuid4(), review_status=ReviewStatus.IN_REVIEW)
    repo = _make_mock_repo(doc)
    service = DocumentLifecycleService(repo)

    with pytest.raises(ValueError, match="review_notes"):
        service.reject_document(doc.id, reviewer_id=uuid4(), review_notes="   ")


# --- SupabaseDocumentRepository RPC & filtering tests ---

def test_supabase_repo_transition_review_status_atomic():
    doc_id = uuid4()
    reviewer_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()

    mock_client = MagicMock()
    mock_client.rpc.return_value.execute.return_value.data = {
        "status": "updated",
        "document": {
            "id": str(doc_id),
            "review_status": "approved",
            "reviewed_by": str(reviewer_id),
            "reviewed_at": now,
            "review_notes": "Approved",
            "created_at": now,
            "updated_at": now,
        },
    }

    repo = SupabaseDocumentRepository(mock_client)
    updated = repo.transition_review_status_atomic(
        doc_id,
        target_status=ReviewStatus.APPROVED,
        reviewer_id=reviewer_id,
        review_notes="Approved",
    )
    assert updated.review_status == ReviewStatus.APPROVED
    assert updated.reviewed_by == reviewer_id

    mock_client.rpc.return_value.execute.return_value.data = {
        "status": "invalid_transition",
        "current_status": "pending_review",
    }
    with pytest.raises(InvalidReviewTransitionError):
        repo.transition_review_status_atomic(
            doc_id, target_status=ReviewStatus.APPROVED, reviewer_id=reviewer_id
        )


# --- FastAPI endpoint tests ---

def test_review_endpoints_return_503_when_supabase_unconfigured(client, monkeypatch):
    monkeypatch.setattr("app.api.review_routes.get_optional_supabase_client", lambda: None)
    doc_id = uuid4()
    assert client.get("/documents/approved").status_code == 503
    assert client.get(f"/documents/{doc_id}/review").status_code == 503
    assert client.post(f"/documents/{doc_id}/submit-review").status_code == 503


def test_review_endpoints_workflow_and_approved_filtering(client):
    uploader_id = uuid4()
    reviewer_id = uuid4()
    doc_id = uuid4()

    uploader_user = AuthenticatedUser(
        user_id=uploader_id,
        email="uploader@example.com",
        role="uploader",
        app_metadata={"role": "uploader"},
    )
    self_reviewer_user = AuthenticatedUser(
        user_id=uploader_id,
        email="uploader@example.com",
        role="reviewer",
        app_metadata={"role": "reviewer"},
    )
    reviewer_user = AuthenticatedUser(
        user_id=reviewer_id,
        email="reviewer@example.com",
        role="reviewer",
        app_metadata={"role": "reviewer"},
    )

    pending_doc = DocumentRecord(
        id=doc_id,
        uploader_id=uploader_id,
        document_owner_id=uploader_id,
        review_status=ReviewStatus.PENDING_REVIEW,
    )
    in_review_doc = pending_doc.model_copy(update={"review_status": ReviewStatus.IN_REVIEW})
    approved_doc = in_review_doc.model_copy(
        update={
            "review_status": ReviewStatus.APPROVED,
            "reviewed_by": reviewer_id,
            "reviewed_at": datetime.now(timezone.utc),
            "review_notes": "LGTM",
        }
    )

    mock_repo = MagicMock(spec=SupabaseDocumentRepository)
    app.dependency_overrides[get_review_repository] = lambda: mock_repo
    app.dependency_overrides[get_current_user] = lambda: reviewer_user
    try:
        # Unapproved document check
        mock_repo.get_document.return_value = pending_doc
        res_state = client.get(f"/documents/{doc_id}/review")
        assert res_state.status_code == 200
        assert res_state.json()["is_approved_knowledge"] is False

        # Cannot approve directly from pending_review -> 409
        res_direct_approve = client.post(f"/documents/{doc_id}/approve")
        assert res_direct_approve.status_code == 409

        # Submit for review -> 200
        app.dependency_overrides[get_current_user] = lambda: uploader_user
        mock_repo.transition_review_status_atomic.return_value = in_review_doc
        res_submit = client.post(
            f"/documents/{doc_id}/submit-review",
            json={"notes": "Please review"},
        )
        assert res_submit.status_code == 200
        assert res_submit.json()["review_status"] == "in_review"
        assert res_submit.json()["is_approved_knowledge"] is False

        # Non-reviewer role -> 403
        mock_repo.get_document.return_value = in_review_doc
        res_non_reviewer = client.post(f"/documents/{doc_id}/approve")
        assert res_non_reviewer.status_code == 403

        # Self-approval by uploader (even with reviewer role) -> 403
        app.dependency_overrides[get_current_user] = lambda: self_reviewer_user
        res_self = client.post(f"/documents/{doc_id}/approve")
        assert res_self.status_code == 403

        # Reject without comments -> 422
        app.dependency_overrides[get_current_user] = lambda: reviewer_user
        res_reject_no_notes = client.post(
            f"/documents/{doc_id}/reject",
            json={"review_notes": "  "},
        )
        assert res_reject_no_notes.status_code == 422

        # Approve by distinct authorized reviewer -> 200
        mock_repo.transition_review_status_atomic.return_value = approved_doc
        res_approve = client.post(
            f"/documents/{doc_id}/approve",
            json={"review_notes": "LGTM"},
        )
        assert res_approve.status_code == 200
        body = res_approve.json()
        assert body["review_status"] == "approved"
        assert body["is_approved_knowledge"] is True
        assert body["reviewed_by"] == str(reviewer_id)
        assert body["uploader_id"] == str(uploader_id)

        # Approved knowledge listing returns only approved documents
        mock_repo.list_approved_documents.return_value = [approved_doc]
        res_approved_list = client.get("/documents/approved")
        assert res_approved_list.status_code == 200
        assert res_approved_list.json()["count"] == 1
        assert res_approved_list.json()["documents"][0]["document_id"] == str(doc_id)
    finally:
        app.dependency_overrides.clear()


def test_review_migration_sql_contains_rpc_and_service_role_grant():
    migration_path = (
        Path(__file__).resolve().parent.parent
        / "supabase"
        / "migrations"
        / "202612300003_atomic_review_workflow_rpc.sql"
    )
    assert migration_path.is_file()
    sql = migration_path.read_text(encoding="utf-8")
    assert "CREATE OR REPLACE FUNCTION transition_review_status_atomic" in sql
    assert "INSERT INTO document_audit_logs" in sql
    assert "GRANT EXECUTE ON FUNCTION transition_review_status_atomic" in sql
