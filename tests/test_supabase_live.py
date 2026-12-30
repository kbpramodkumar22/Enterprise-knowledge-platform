import pytest

from app.core.config import get_supabase_settings
from app.core.supabase_client import get_supabase_client
from app.repositories.supabase_document_repository import SupabaseDocumentRepository


@pytest.mark.live
@pytest.mark.skipif(
    not get_supabase_settings().is_configured,
    reason="Supabase credentials not configured in environment/.env",
)
def test_live_supabase_read_only_tables_and_storage_list():
    """
    Read-only live Supabase verification:
    - Verifies client authentication and SELECT on core tables (limit 1).
    - Verifies Storage bucket listing without modifying or deleting any data.
    """
    client = get_supabase_client()
    repo = SupabaseDocumentRepository(client)

    # Read-only queries against existing tables (must not fail or mutate)
    for table_name in (
        "documents",
        "document_versions",
        "processing_jobs",
        "duplicate_detections",
        "document_audit_logs",
    ):
        res = client.table(table_name).select("id").limit(1).execute()
        assert isinstance(res.data, list)

    # Verify checksum lookup query contract works against live PostgREST
    assert repo.find_version_by_checksum("0" * 64) is None

    # Verify approved-knowledge filter excludes unapproved documents
    approved_docs = repo.list_approved_documents()
    assert all(doc.review_status.value == "approved" for doc in approved_docs)

    # Verify Storage API connectivity (list buckets, read-only)
    buckets = client.storage.list_buckets()
    assert isinstance(buckets, list)
