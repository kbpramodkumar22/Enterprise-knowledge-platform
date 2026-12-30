# AI Metadata Enrichment Pipeline

## 1. Overview
The AI Metadata Enrichment Engine extracts structured, evidence-backed enterprise metadata from uploaded documents (PDF, DOCX, XLSX, PPTX) while preserving human-approved metadata, ownership, and auditability.

## 2. Processing Data Flow

```text
POST /documents/{document_id}/enrich (Authenticated Owner / Uploader / Reviewer)
  │
  ├─ 1. Authorize caller & verify no active/completed enrichment exists (uq_document_enrichments_active_or_done)
  ├─ 2. Create document_enrichments row (status = 'processing', provider, model)
  ├─ 3. Fetch document binary from private Supabase Storage (with local fallback)
  ├─ 4. Extract text via format-specific service (PDF / DOCX / XLSX / PPTX)
  ├─ 5. Assess extraction quality (assess_extraction_quality)
  │     └─ Insufficient / empty -> save status = 'skipped_low_quality' (no LLM call)
  ├─ 6. Call configured LLMProvider (Gemini or Claude, no automatic failover)
  ├─ 7. Validate JSON strictly via Pydantic v2 (AIMetadataOutput)
  └─ 8. Persist atomically via save_ai_enrichment_result_atomic RPC:
        ├─ Update document_enrichments (status = 'completed', metadata, token_usage, latency_ms)
        ├─ Populate empty descriptive fields on documents ONLY if review_status <> 'approved'
        └─ Append immutable document_audit_logs entry
```

## 3. API Endpoints
All enrichment endpoints require a verified Supabase Auth Bearer token (`get_current_user`) and restrict access to the document's `uploader_id`, `document_owner_id`, or an authorized `reviewer`/`admin`.

- `POST /documents/{document_id}/enrich?async_mode=false` — Triggers enrichment (`200`, `403`, `404`, `409` if already enriched/processing, `502` on provider/validation error, `503` if unconfigured, `504` on timeout).
- `POST /documents/{document_id}/enrich/retry` — Safely retries a `failed` enrichment run (`409` if latest run is not `failed`).
- `GET /documents/{document_id}/enrichment-status` — Returns the latest enrichment status, provider/model, quality percentage, and error message.
- `GET /documents/{document_id}/metadata` — Returns the latest validated `AIMetadataOutput`, token usage, and `low_confidence_warning`.

## 4. Governance & Safety Guarantees
- **No AI Approval or Ownership Override**: AI output cannot modify `review_status`, `uploader_id`, or `document_owner_id`.
- **Human-Approved Metadata Protection**: `save_ai_enrichment_result_atomic` never overwrites `documents` fields when `review_status = 'approved'`, and uses `COALESCE` so existing human-entered values are preserved.
- **Sensitivity Is Advisory Only**: `sensitivity_suggestion` is a classification hint and never grants or revokes access.
- **Duplicate Prevention**: `uq_document_enrichments_active_or_done` prevents repeated concurrent or duplicate LLM calls on the same document version.

## 5. Limitations
- Requires [202612310004_ai_metadata_enrichment.sql](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/supabase/migrations/202612310004_ai_metadata_enrichment.sql) to be applied to live Supabase before live DB persistence works.
- Requires `GEMINI_API_KEY` (or `ANTHROPIC_API_KEY` when `LLM_PROVIDER=claude`) in `.env` for live LLM calls.
- Scanned image-only PDFs without OCR produce `skipped_low_quality` rather than calling the LLM.
