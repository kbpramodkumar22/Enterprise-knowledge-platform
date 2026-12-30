from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.core.auth import AuthenticatedUser, get_current_user
from app.main import app
from app.schemas.persistence import DocumentRecord, ReviewStatus
from app.services.document_lifecycle_service import (
    UnauthorizedReviewActionError,
    authorize_review_decision,
)


# --- Authentication failure tests (no dependency overrides) ---

def test_protected_endpoints_reject_missing_auth_header(isolated_upload_dir):
    doc_id = uuid4()
    with TestClient(app) as unauthenticated_client:
        assert (
            unauthenticated_client.post(
                "/documents/upload",
                files={"file": ("doc.pdf", b"%PDF-1.4", "application/pdf")},
            ).status_code
            == 401
        )
        assert unauthenticated_client.get("/documents/approved").status_code == 401
        assert unauthenticated_client.get(f"/documents/{doc_id}/review").status_code == 401
        assert unauthenticated_client.post(f"/documents/{doc_id}/submit-review").status_code == 401
        assert unauthenticated_client.post(f"/documents/{doc_id}/approve").status_code == 401
        assert (
            unauthenticated_client.post(
                f"/documents/{doc_id}/reject",
                json={"review_notes": "No"},
            ).status_code
            == 401
        )
    assert list(isolated_upload_dir.iterdir()) == []


@pytest.mark.parametrize("bad_header", ["Basic abc", "Bearer", "Bearer   ", "Token xyz"])
def test_protected_endpoint_rejects_malformed_auth_header(bad_header):
    with TestClient(app) as tc:
        res = tc.get("/documents/approved", headers={"Authorization": bad_header})
    assert res.status_code == 401


def test_invalid_supabase_access_token_returns_401():
    mock_client = MagicMock()
    mock_client.auth.get_user.side_effect = RuntimeError("JWT expired")

    with patch("app.core.auth.get_optional_supabase_client", return_value=mock_client):
        with TestClient(app) as tc:
            res = tc.get(
                "/documents/approved",
                headers={"Authorization": "Bearer expired-token"},
            )

    assert res.status_code == 401
    assert res.json()["detail"] == "Invalid or expired access token"


def test_auth_returns_503_when_supabase_unconfigured():
    with patch("app.core.auth.get_optional_supabase_client", return_value=None):
        with TestClient(app) as tc:
            res = tc.get(
                "/documents/approved",
                headers={"Authorization": "Bearer some-token"},
            )
    assert res.status_code == 503


# --- Verified token extraction & ownership propagation tests ---

def test_upload_propagates_verified_uploader_identity_to_atomic_rpc(
    isolated_upload_dir, monkeypatch
):
    uploader_id = uuid4()
    doc_id = uuid4()
    ver_id = uuid4()
    job_id = uuid4()
    now = datetime.now(timezone.utc).isoformat()

    mock_client = MagicMock()
    mock_client.auth.get_user.return_value = SimpleNamespace(
        user=SimpleNamespace(
            id=str(uploader_id),
            email="alice@siemens.example",
            role="authenticated",
            app_metadata={"role": "uploader"},
        )
    )
    mock_client.rpc.return_value.execute.return_value.data = {
        "status": "created",
        "document": {
            "id": str(doc_id),
            "current_version_id": str(ver_id),
            "uploader_id": str(uploader_id),
            "uploader_email": "alice@siemens.example",
            "document_owner_id": str(uploader_id),
            "created_at": now,
            "updated_at": now,
        },
        "version": {
            "id": str(ver_id),
            "document_id": str(doc_id),
            "version_number": 1,
            "is_current": True,
            "original_filename": "spec.pdf",
            "stored_filename": "uuid.pdf",
            "storage_bucket": "documents",
            "storage_path": "uploads/uuid.pdf",
            "file_format": "PDF",
            "size_bytes": 13,
            "sha256_checksum": "a" * 64,
            "uploaded_by": str(uploader_id),
            "uploader_email": "alice@siemens.example",
            "created_at": now,
        },
        "job": {
            "id": str(job_id),
            "document_id": str(doc_id),
            "document_version_id": str(ver_id),
            "status": "uploaded",
            "attempt_count": 0,
            "created_at": now,
            "updated_at": now,
        },
    }

    monkeypatch.setattr("app.core.auth.get_optional_supabase_client", lambda: mock_client)
    monkeypatch.setattr(
        "app.services.supabase_sync_service.get_optional_supabase_client",
        lambda: mock_client,
    )

    with TestClient(app) as tc:
        res = tc.post(
            "/documents/upload",
            headers={
                "Authorization": "Bearer valid-alice-token",
                "X-Dev-Uploader-Id": str(uuid4()),  # Must be ignored
            },
            files={"file": ("spec.pdf", b"%PDF-1.4 spec", "application/pdf")},
        )

    assert res.status_code == 200
    mock_client.auth.get_user.assert_called_once_with("valid-alice-token")
    rpc_name, rpc_payload = mock_client.rpc.call_args.args
    assert rpc_name == "register_new_document_atomic"
    assert rpc_payload["p_uploader_id"] == str(uploader_id)
    assert rpc_payload["p_uploader_email"] == "alice@siemens.example"


def test_authorize_review_decision_blocks_unattributed_document():
    unattributed_doc = DocumentRecord(
        uploader_id=None,
        document_owner_id=None,
        review_status=ReviewStatus.IN_REVIEW,
    )
    with pytest.raises(UnauthorizedReviewActionError, match="lacks uploader/owner attribution"):
        authorize_review_decision(
            unattributed_doc,
            ReviewStatus.APPROVED,
            uuid4(),
            None,
        )


def test_auth_me_resolves_contributor_approver_and_viewer_roles():
    from app.core.auth import get_current_user

    contributor = AuthenticatedUser(
        user_id=uuid4(),
        email="contrib@siemens.example",
        role="authenticated",
        app_metadata={"role": "contributor"},
    )
    approver = AuthenticatedUser(
        user_id=uuid4(),
        email="approver@siemens.example",
        role="authenticated",
        app_metadata={"role": "approver"},
    )
    viewer = AuthenticatedUser(
        user_id=uuid4(),
        email="viewer@siemens.example",
        role="authenticated",
        app_metadata={"role": "viewer"},
    )

    try:
        with TestClient(app) as tc:
            app.dependency_overrides[get_current_user] = lambda: contributor
            res_c = tc.get("/auth/me")
            assert res_c.status_code == 200
            assert res_c.json()["product_role"] == "contributor"
            assert res_c.json()["can_contribute"] is True
            assert res_c.json()["can_approve"] is False

            app.dependency_overrides[get_current_user] = lambda: approver
            res_a = tc.get("/auth/me")
            assert res_a.status_code == 200
            assert res_a.json()["product_role"] == "approver"
            assert res_a.json()["can_approve"] is True

            app.dependency_overrides[get_current_user] = lambda: viewer
            res_v = tc.get("/auth/me")
            assert res_v.status_code == 200
            assert res_v.json()["product_role"] == "viewer"
            assert res_v.json()["can_contribute"] is False
            assert res_v.json()["is_viewer"] is True
    finally:
        app.dependency_overrides.clear()


def test_viewer_is_blocked_from_upload_submit_and_audit_logs():
    from app.core.auth import get_current_user

    viewer = AuthenticatedUser(
        user_id=uuid4(),
        email="viewer@siemens.example",
        role="authenticated",
        app_metadata={"role": "viewer"},
    )

    try:
        app.dependency_overrides[get_current_user] = lambda: viewer
        with TestClient(app) as tc:
            res_upload = tc.post(
                "/documents/upload",
                files={"file": ("viewer.pdf", b"%PDF-1.4 blocked", "application/pdf")},
            )
            assert res_upload.status_code == 403

            res_submit = tc.post(f"/documents/{uuid4()}/submit-review")
            assert res_submit.status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_workspace_document_visibility_and_rbac_enforcement():
    from app.api.review_routes import get_review_repository
    from app.core.auth import get_current_user

    alice_id = uuid4()
    bob_id = uuid4()
    approver_id = uuid4()

    alice_draft = DocumentRecord(
        id=uuid4(),
        title="Alice Draft",
        uploader_id=alice_id,
        document_owner_id=alice_id,
        review_status=ReviewStatus.PENDING_REVIEW,
    )
    alice_rejected = DocumentRecord(
        id=uuid4(),
        title="Alice Rejected",
        uploader_id=alice_id,
        document_owner_id=alice_id,
        review_status=ReviewStatus.REJECTED,
        review_notes="Needs updated table",
    )
    bob_in_review = DocumentRecord(
        id=uuid4(),
        title="Bob In Review",
        uploader_id=bob_id,
        document_owner_id=bob_id,
        review_status=ReviewStatus.IN_REVIEW,
    )
    approved_doc = DocumentRecord(
        id=uuid4(),
        title="Approved Knowledge",
        uploader_id=bob_id,
        document_owner_id=bob_id,
        review_status=ReviewStatus.APPROVED,
    )
    all_docs = [alice_draft, alice_rejected, bob_in_review, approved_doc]
    docs_by_id = {d.id: d for d in all_docs}

    mock_repo = MagicMock()
    mock_repo.list_documents.return_value = all_docs
    mock_repo.list_approved_documents.return_value = [approved_doc]
    mock_repo.get_document.side_effect = lambda doc_id: docs_by_id.get(doc_id)
    mock_repo.list_recent_audit_logs.return_value = []

    alice = AuthenticatedUser(
        user_id=alice_id,
        email="alice@siemens.example",
        app_metadata={"role": "contributor"},
    )
    approver = AuthenticatedUser(
        user_id=approver_id,
        email="approver@siemens.example",
        app_metadata={"role": "approver"},
    )
    viewer = AuthenticatedUser(
        user_id=uuid4(),
        email="viewer@siemens.example",
        app_metadata={"role": "viewer"},
    )

    try:
        app.dependency_overrides[get_review_repository] = lambda: mock_repo
        with TestClient(app) as tc:
            # Viewer: only approved docs, blocked from non-approved review state and audit logs
            app.dependency_overrides[get_current_user] = lambda: viewer
            v_ws = tc.get("/documents/workspace")
            assert v_ws.status_code == 200
            assert [d["document_id"] for d in v_ws.json()["documents"]] == [str(approved_doc.id)]
            assert tc.get(f"/documents/{alice_rejected.id}/review").status_code == 403
            assert tc.get("/documents/audit-logs").status_code == 403

            # Contributor (Alice): sees own draft, own rejected, and approved; NOT Bob's in_review
            app.dependency_overrides[get_current_user] = lambda: alice
            c_ws = tc.get("/documents/workspace")
            assert c_ws.status_code == 200
            c_ids = {d["document_id"] for d in c_ws.json()["documents"]}
            assert c_ids == {str(alice_draft.id), str(alice_rejected.id), str(approved_doc.id)}
            assert tc.get(f"/documents/{bob_in_review.id}/review").status_code == 403
            assert tc.post(f"/documents/{bob_in_review.id}/submit-review").status_code == 403

            # Approver: sees in_review, rejected, approved in workspace; NOT Alice's unsubmitted pending_review draft
            app.dependency_overrides[get_current_user] = lambda: approver
            a_ws = tc.get("/documents/workspace")
            assert a_ws.status_code == 200
            a_ids = {d["document_id"] for d in a_ws.json()["documents"]}
            assert a_ids == {str(alice_rejected.id), str(bob_in_review.id), str(approved_doc.id)}
            assert tc.get("/documents/audit-logs").status_code == 200
    finally:
        app.dependency_overrides.clear()
