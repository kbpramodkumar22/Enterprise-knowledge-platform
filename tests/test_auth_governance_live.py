import secrets
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pymupdf
import pytest

from app.core.config import get_supabase_settings
from app.core.supabase_client import get_supabase_client
from app.main import UPLOAD_DIR, app
from app.repositories.supabase_document_repository import SupabaseDocumentRepository
from app.repositories.supabase_storage_repository import SupabaseStorageRepository
from app.services.checksum_service import compute_sha256_bytes


def _build_unique_pdf(marker: str) -> bytes:
    doc = pymupdf.open()
    try:
        page = doc.new_page()
        page.insert_text((72, 72), f"Automated Auth Governance Test {marker}")
        return doc.tobytes()
    finally:
        doc.close()


@pytest.fixture()
def provisioned_auth_users():
    """
    Provision isolated uploader and reviewer users in Supabase Auth,
    sign them in to obtain real JWT access tokens, and delete the test users on teardown.
    """
    admin_client = get_supabase_client()
    run_tag = uuid4().hex[:10]
    uploader_email = f"e2e-uploader-{run_tag}@example.com"
    reviewer_email = f"e2e-reviewer-{run_tag}@example.com"
    uploader_password = secrets.token_urlsafe(24)
    reviewer_password = secrets.token_urlsafe(24)

    created_user_ids: list[str] = []
    try:
        uploader_res = admin_client.auth.admin.create_user(
            {
                "email": uploader_email,
                "password": uploader_password,
                "email_confirm": True,
                "app_metadata": {"role": "uploader"},
            }
        )
        uploader_id = str(uploader_res.user.id)
        created_user_ids.append(uploader_id)

        reviewer_res = admin_client.auth.admin.create_user(
            {
                "email": reviewer_email,
                "password": reviewer_password,
                "email_confirm": True,
                "app_metadata": {"role": "reviewer"},
            }
        )
        reviewer_id = str(reviewer_res.user.id)
        created_user_ids.append(reviewer_id)

        # Sign in using separate client instances so admin_client session is untouched
        uploader_session = get_supabase_client().auth.sign_in_with_password(
            {"email": uploader_email, "password": uploader_password}
        )
        reviewer_session = get_supabase_client().auth.sign_in_with_password(
            {"email": reviewer_email, "password": reviewer_password}
        )

        yield {
            "admin_client": admin_client,
            "uploader_id": UUID(uploader_id),
            "uploader_email": uploader_email,
            "uploader_password": uploader_password,
            "uploader_token": uploader_session.session.access_token,
            "reviewer_id": UUID(reviewer_id),
            "reviewer_email": reviewer_email,
            "reviewer_token": reviewer_session.session.access_token,
        }
    finally:
        for uid in created_user_ids:
            try:
                admin_client.auth.admin.delete_user(uid)
            except Exception:
                pass


@pytest.mark.live
@pytest.mark.skipif(
    not get_supabase_settings().is_configured,
    reason="Supabase credentials not configured in environment/.env",
)
def test_live_auth_ownership_and_review_governance_e2e(provisioned_auth_users):
    """
    Full live integration test using real Supabase Auth JWTs, FastAPI routes,
    Supabase Storage, and PostgreSQL RPCs (no auth/repository overrides).
    """
    users = provisioned_auth_users
    admin_client = users["admin_client"]
    uploader_id = users["uploader_id"]
    reviewer_id = users["reviewer_id"]
    uploader_headers = {"Authorization": f"Bearer {users['uploader_token']}"}
    reviewer_headers = {"Authorization": f"Bearer {users['reviewer_token']}"}

    marker = uuid4().hex[:10]
    pdf_bytes = _build_unique_pdf(marker)
    checksum = compute_sha256_bytes(pdf_bytes)
    stored_filename: str | None = None

    # Ensure no leftover dependency overrides interfere with real JWT verification
    app.dependency_overrides.clear()

    try:
        with TestClient(app) as tc:
            # 1. Negative auth checks (missing & invalid tokens)
            assert (
                tc.post(
                    "/documents/upload",
                    files={"file": ("unauth.pdf", pdf_bytes, "application/pdf")},
                ).status_code
                == 401
            )
            assert (
                tc.get(
                    "/documents/approved",
                    headers={"Authorization": "Bearer invalid-jwt-token"},
                ).status_code
                == 401
            )

            # 2. Uploader uploads synthetic PDF
            upload_res = tc.post(
                "/documents/upload",
                headers=uploader_headers,
                files={"file": (f"gov-{marker}.pdf", pdf_bytes, "application/pdf")},
            )
            assert upload_res.status_code == 200
            stored_filename = upload_res.json()["stored_filename"]

            # 3. Verify uploader_id & document_owner_id in PostgreSQL
            doc_repo = SupabaseDocumentRepository(admin_client)
            version = doc_repo.find_version_by_checksum(checksum)
            assert version is not None
            doc = doc_repo.get_document(version.document_id)
            assert doc is not None
            assert doc.uploader_id == uploader_id
            assert doc.uploader_email == users["uploader_email"]
            assert doc.document_owner_id == uploader_id

            # 4. Uploader submits document for review
            submit_res = tc.post(
                f"/documents/{doc.id}/submit-review",
                headers=uploader_headers,
                json={"notes": "Submitting for automated governance test"},
            )
            assert submit_res.status_code == 200
            assert submit_res.json()["review_status"] == "in_review"
            assert submit_res.json()["is_approved_knowledge"] is False

            # 5. Uploader (non-reviewer) attempts approval and rejection -> 403
            assert (
                tc.post(f"/documents/{doc.id}/approve", headers=uploader_headers).status_code
                == 403
            )
            assert (
                tc.post(
                    f"/documents/{doc.id}/reject",
                    headers=uploader_headers,
                    json={"review_notes": "Self reject attempt"},
                ).status_code
                == 403
            )

            # 6. Even if uploader is granted reviewer role, separation of duties blocks self-approval -> 403
            admin_client.auth.admin.update_user_by_id(
                str(uploader_id), {"app_metadata": {"role": "reviewer"}}
            )
            elevated_session = get_supabase_client().auth.sign_in_with_password(
                {"email": users["uploader_email"], "password": users["uploader_password"]}
            )
            elevated_headers = {"Authorization": f"Bearer {elevated_session.session.access_token}"}
            assert (
                tc.post(f"/documents/{doc.id}/approve", headers=elevated_headers).status_code
                == 403
            )

            # 7. Distinct authorized reviewer approves -> 200
            approve_res = tc.post(
                f"/documents/{doc.id}/approve",
                headers=reviewer_headers,
                json={"review_notes": "Approved by independent reviewer"},
            )
            assert approve_res.status_code == 200
            approved_body = approve_res.json()
            assert approved_body["review_status"] == "approved"
            assert approved_body["is_approved_knowledge"] is True
            assert approved_body["reviewed_by"] == str(reviewer_id)
            assert approved_body["uploader_id"] == str(uploader_id)
            assert approved_body["document_owner_id"] == str(uploader_id)

            # 8. Verify PostgreSQL state & immutable audit history
            persisted_doc = doc_repo.get_document(doc.id)
            assert persisted_doc is not None
            assert persisted_doc.reviewed_by == reviewer_id
            assert persisted_doc.uploader_id == uploader_id
            assert persisted_doc.document_owner_id == uploader_id

            audit_logs = doc_repo.list_audit_logs(doc.id)
            actions = [entry.action.value for entry in audit_logs]
            assert "document_created" in actions
            assert actions.count("review_updated") >= 2

            approved_list = tc.get("/documents/approved", headers=uploader_headers)
            assert approved_list.status_code == 200
            approved_ids = [item["document_id"] for item in approved_list.json()["documents"]]
            assert str(doc.id) in approved_ids
    finally:
        # Clean up only temporary storage files; retain immutable audit/DB records
        if stored_filename:
            (UPLOAD_DIR / stored_filename).unlink(missing_ok=True)
            try:
                SupabaseStorageRepository(admin_client).delete_object(
                    "documents", f"uploads/{stored_filename}"
                )
            except Exception:
                pass
