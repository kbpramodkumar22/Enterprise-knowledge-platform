# Supabase Database & Storage Architecture

This document describes how the FastAPI application, Supabase PostgreSQL, and Supabase Storage are designed to work together for the Enterprise AI Knowledge Platform.

## 1. Schema Overview

Defined in [202612300001_initial_knowledge_platform_schema.sql](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/supabase/migrations/202612300001_initial_knowledge_platform_schema.sql):

| Table | Purpose |
| --- | --- |
| `documents` | Logical document record with permanent UUID `id`, `current_version_id`, descriptive metadata, ownership/uploader attribution, and `review_status`. |
| `document_versions` | Immutable per-upload file metadata (`storage_bucket`, `storage_path`, `file_format`, `size_bytes`, `page_count`), `version_number`, `supersedes_version_id`, `is_current`, and `sha256_checksum`. |
| `processing_jobs` | Tracks extraction/ingestion lifecycle (`uploaded` → `queued` → `processing` → `completed` / `failed`), `attempt_count`, and `error_message`. |
| `duplicate_detections` | Records SHA-256 checksum matches (`rejected`, `linked_existing`, or `new_version`) for auditability. |
| `document_audit_logs` | Immutable governance history (`document_created`, `version_uploaded`, `version_superseded`, `review_updated`, etc.) with `previous_state` and `new_state` JSONB snapshots. |

## 2. API, PostgreSQL, and Supabase Storage Flow

```text
Client ──POST /documents/upload──▶ FastAPI
                                     │
                                     ├─ 1. Stream file & compute SHA-256 (checksum_service.py)
                                     ├─ 2. Check document_versions.sha256_checksum
                                     │     ├─ Match found ─▶ log duplicate_detections + audit_logs ─▶ 409/linked
                                     │     └─ Unique ─────▶ upload binary to Supabase Storage (documents/<doc_id>/v<n>/<uuid>.<ext>)
                                     │                      └─ insert documents + document_versions + processing_jobs(uploaded) + audit_logs
                                     │
                                     ▼
Extraction Worker / Endpoint ──▶ Transition processing_jobs: queued -> processing -> completed/failed
                                     └─ Read object from Supabase Storage via StorageRepository
                                     └─ Run format-specific extractor (PDF/DOCX/XLSX/PPTX)
```

## 3. Versioning & Supersession

- A logical document keeps its permanent `documents.id` (`UUID`) across its lifetime.
- Uploading a revised file creates a new `document_versions` row with incremented `version_number`, `supersedes_version_id` pointing to the prior version, and `is_current = TRUE`.
- A partial unique index (`uq_document_single_current_version`) guarantees at most one `is_current = TRUE` row per `document_id`.

## 4. Python Interfaces

- **Schemas**: [persistence.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/schemas/persistence.py)
- **Checksum Utility**: [checksum_service.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/services/checksum_service.py)
- **Repository Contracts**: [base.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/repositories/base.py) (`DocumentRepository`, `StorageRepository`)
- **Lifecycle Service**: [document_lifecycle_service.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/services/document_lifecycle_service.py)

## 5. Security, RLS, and Storage Posture

- **Row Level Security (RLS)**: Enabled on all 5 tables (`documents`, `document_versions`, `processing_jobs`, `duplicate_detections`, `document_audit_logs`) with **default-deny** for `anon` and `authenticated` roles until explicit user/department policies are added.
- **Service-Role Access**: The FastAPI backend will authenticate to Supabase using `SUPABASE_SERVICE_ROLE_KEY` (kept strictly server-side in environment variables, never exposed to clients or committed to Git).
- **Future Authenticated-User Policies**: Before enabling direct client queries, add `CREATE POLICY` rules scoped by `auth.uid()` / department claims (e.g., `document_owner_id = auth.uid()` or role-based reviewer policies), while keeping `document_audit_logs` append-only (`REVOKE UPDATE, DELETE` + `trg_audit_logs_immutable`).
- **Supabase Storage Security**:
  - Store binaries in a **private** `documents` bucket (accessed via short-lived signed URLs from `StorageRepository.get_signed_url()`).
  - Validate every `storage_path` with `validate_storage_path()` in [base.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/repositories/base.py) before calling Supabase Storage to prevent path traversal.
  - Configure `storage.objects` RLS policies so only authenticated/authorized roles or `service_role` can read or write objects.

## 6. Pending Provisioning (Requires Live Supabase Project)

The following items cannot be completed until a Supabase project is provisioned:
1. Running `supabase/migrations/202612300001_initial_knowledge_platform_schema.sql` against the target PostgreSQL instance.
2. Providing `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` (or database connection string) via environment variables.
3. Implementing concrete `SupabaseDocumentRepository` and `SupabaseStorageRepository` adapters using the Supabase Python SDK / `psycopg`.
4. Creating the `documents` Supabase Storage bucket and configuring Row-Level Security (RLS) policies for authenticated users and service roles.
5. Wiring the upload and extraction FastAPI endpoints to persist records instead of local filesystem-only storage.
