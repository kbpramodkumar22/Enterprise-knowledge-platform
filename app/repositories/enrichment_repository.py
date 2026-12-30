from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from postgrest.exceptions import APIError
from supabase import Client

from app.schemas.ai_enrichment import (
    AIMetadataOutput,
    DocumentEnrichmentRecord,
    EnrichmentStatus,
    LLMTokenUsage,
)


class DuplicateEnrichmentError(Exception):
    """Raised when an active or completed enrichment already exists for a version."""


def _is_unique_violation(error: APIError) -> bool:
    code = getattr(error, "code", None)
    if code == "23505":
        return True
    msg = str(error).lower()
    return "23505" in msg or "duplicate key" in msg


@runtime_checkable
class EnrichmentRepository(Protocol):
    """Persistence contract for AI metadata enrichment runs."""

    def create_enrichment(
        self, record: DocumentEnrichmentRecord
    ) -> DocumentEnrichmentRecord: ...

    def get_enrichment(self, enrichment_id: UUID) -> DocumentEnrichmentRecord | None: ...

    def get_latest_for_version(
        self, document_version_id: UUID
    ) -> DocumentEnrichmentRecord | None: ...

    def get_latest_for_document(
        self, document_id: UUID
    ) -> DocumentEnrichmentRecord | None: ...

    def save_enrichment_result(
        self,
        enrichment_id: UUID,
        *,
        status: EnrichmentStatus,
        metadata: AIMetadataOutput | None = None,
        token_usage: LLMTokenUsage | None = None,
        latency_ms: int | None = None,
        error_message: str | None = None,
        actor_id: UUID | None = None,
    ) -> DocumentEnrichmentRecord: ...


class SupabaseEnrichmentRepository:
    """Supabase PostgreSQL adapter for `document_enrichments` and atomic enrichment RPC."""

    def __init__(self, client: Client):
        self._client = client

    def create_enrichment(
        self, record: DocumentEnrichmentRecord
    ) -> DocumentEnrichmentRecord:
        payload = record.model_dump(mode="json")
        try:
            res = self._client.table("document_enrichments").insert(payload).execute()
            return DocumentEnrichmentRecord.model_validate(res.data[0])
        except APIError as exc:
            if _is_unique_violation(exc):
                raise DuplicateEnrichmentError(
                    f"Enrichment already exists or is in progress for version {record.document_version_id}"
                ) from exc
            raise

    def get_enrichment(self, enrichment_id: UUID) -> DocumentEnrichmentRecord | None:
        res = (
            self._client.table("document_enrichments")
            .select("*")
            .eq("id", str(enrichment_id))
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return DocumentEnrichmentRecord.model_validate(res.data[0])

    def get_latest_for_version(
        self, document_version_id: UUID
    ) -> DocumentEnrichmentRecord | None:
        res = (
            self._client.table("document_enrichments")
            .select("*")
            .eq("document_version_id", str(document_version_id))
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return DocumentEnrichmentRecord.model_validate(res.data[0])

    def get_latest_for_document(
        self, document_id: UUID
    ) -> DocumentEnrichmentRecord | None:
        res = (
            self._client.table("document_enrichments")
            .select("*")
            .eq("document_id", str(document_id))
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if not res.data:
            return None
        return DocumentEnrichmentRecord.model_validate(res.data[0])

    def save_enrichment_result(
        self,
        enrichment_id: UUID,
        *,
        status: EnrichmentStatus,
        metadata: AIMetadataOutput | None = None,
        token_usage: LLMTokenUsage | None = None,
        latency_ms: int | None = None,
        error_message: str | None = None,
        actor_id: UUID | None = None,
    ) -> DocumentEnrichmentRecord:
        payload: dict[str, Any] = {
            "p_enrichment_id": str(enrichment_id),
            "p_status": status.value,
            "p_metadata": metadata.model_dump(mode="json") if metadata else None,
            "p_token_usage": token_usage.model_dump(mode="json") if token_usage else None,
            "p_latency_ms": latency_ms,
            "p_error_message": error_message,
            "p_actor_id": str(actor_id) if actor_id else None,
        }
        res = self._client.rpc("save_ai_enrichment_result_atomic", payload).execute()
        data = res.data
        if not isinstance(data, dict):
            raise RuntimeError("Unexpected RPC response from save_ai_enrichment_result_atomic")
        if data.get("status") == "not_found":
            raise LookupError(f"Enrichment record not found: {enrichment_id}")
        return DocumentEnrichmentRecord.model_validate(data["enrichment"])
