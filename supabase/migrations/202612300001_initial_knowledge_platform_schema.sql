-- Enterprise AI Knowledge Platform
-- Initial Supabase PostgreSQL schema for documents, versioning, processing jobs,
-- SHA-256 duplicate detection, ownership, review workflow, and audit history.

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Shared trigger function to keep updated_at current
CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- 1. Documents (logical document entity with permanent UUID)
CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    current_version_id UUID NULL,

    -- Descriptive / future AI-enriched metadata
    title TEXT NULL,
    document_type TEXT NULL,
    subject TEXT NULL,
    summary TEXT NULL,
    keywords TEXT[] NOT NULL DEFAULT '{}',
    language TEXT NULL,

    -- Ownership and governance
    department TEXT NULL,
    document_owner_id UUID NULL,
    document_owner_name TEXT NULL,
    uploader_id UUID NULL,
    uploader_email TEXT NULL,

    -- Review and approval lifecycle
    review_status TEXT NOT NULL DEFAULT 'pending_review'
        CHECK (review_status IN ('pending_review', 'in_review', 'approved', 'rejected', 'archived')),
    reviewed_by UUID NULL,
    reviewed_at TIMESTAMPTZ NULL,
    review_notes TEXT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_documents_updated_at ON documents;
CREATE TRIGGER trg_documents_updated_at
    BEFORE UPDATE ON documents
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();

-- 2. Document Versions (immutable file & checksum records with supersession chain)
CREATE TABLE IF NOT EXISTS document_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL CHECK (version_number >= 1),
    supersedes_version_id UUID NULL,
    is_current BOOLEAN NOT NULL DEFAULT TRUE,

    -- File & storage metadata
    original_filename TEXT NOT NULL,
    stored_filename TEXT NOT NULL,
    storage_bucket TEXT NOT NULL DEFAULT 'documents',
    storage_path TEXT NOT NULL,
    file_format TEXT NOT NULL CHECK (file_format IN ('PDF', 'DOCX', 'XLSX', 'PPTX')),
    mime_type TEXT NULL,
    size_bytes BIGINT NOT NULL CHECK (size_bytes >= 0),
    page_count INTEGER NULL CHECK (page_count >= 0),

    -- SHA-256 checksum for integrity and duplicate detection
    sha256_checksum CHAR(64) NOT NULL CHECK (sha256_checksum ~ '^[a-f0-9]{64}$'),

    -- Uploader attribution per version
    uploaded_by UUID NULL,
    uploader_email TEXT NULL,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_document_versions_doc_id_id UNIQUE (document_id, id),
    CONSTRAINT uq_document_version_number UNIQUE (document_id, version_number),
    CONSTRAINT uq_storage_location UNIQUE (storage_bucket, storage_path),
    CONSTRAINT chk_no_self_supersession CHECK (supersedes_version_id IS DISTINCT FROM id),
    CONSTRAINT fk_supersedes_same_document
        FOREIGN KEY (document_id, supersedes_version_id)
        REFERENCES document_versions(document_id, id)
        ON DELETE RESTRICT
);

-- Link documents.current_version_id -> document_versions.id (idempotent)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_documents_current_version'
    ) THEN
        ALTER TABLE documents
            ADD CONSTRAINT fk_documents_current_version
            FOREIGN KEY (current_version_id)
            REFERENCES document_versions(id)
            ON DELETE SET NULL;
    END IF;
END $$;

-- Ensure documents.current_version_id belongs to the same document and is marked current
CREATE OR REPLACE FUNCTION verify_current_version_ownership()
RETURNS TRIGGER AS $$
BEGIN
    IF NEW.current_version_id IS NOT NULL THEN
        IF NOT EXISTS (
            SELECT 1
            FROM document_versions dv
            WHERE dv.id = NEW.current_version_id
              AND dv.document_id = NEW.id
              AND dv.is_current = TRUE
        ) THEN
            RAISE EXCEPTION 'current_version_id % must belong to document % with is_current = TRUE',
                NEW.current_version_id, NEW.id;
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_documents_current_version_ownership ON documents;
CREATE CONSTRAINT TRIGGER trg_documents_current_version_ownership
    AFTER INSERT OR UPDATE OF current_version_id ON documents
    DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW
    EXECUTE FUNCTION verify_current_version_ownership();

-- Ensure at most one current version per document
CREATE UNIQUE INDEX IF NOT EXISTS uq_document_single_current_version
    ON document_versions (document_id)
    WHERE is_current = TRUE;

-- Enforce race-safe SHA-256 uniqueness across active (current) document versions
CREATE UNIQUE INDEX IF NOT EXISTS uq_document_versions_active_sha256
    ON document_versions (sha256_checksum)
    WHERE is_current = TRUE;

-- 3. Processing Jobs (asynchronous extraction / ingestion lifecycle)
CREATE TABLE IF NOT EXISTS processing_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    document_version_id UUID NOT NULL,
    job_type TEXT NOT NULL DEFAULT 'text_extraction',
    status TEXT NOT NULL DEFAULT 'uploaded'
        CHECK (status IN ('uploaded', 'queued', 'processing', 'completed', 'failed')),
    attempt_count INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    error_message TEXT NULL,
    started_at TIMESTAMPTZ NULL,
    completed_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_processing_jobs_version_same_document
        FOREIGN KEY (document_id, document_version_id)
        REFERENCES document_versions(document_id, id)
        ON DELETE CASCADE
);

DROP TRIGGER IF EXISTS trg_processing_jobs_updated_at ON processing_jobs;
CREATE TRIGGER trg_processing_jobs_updated_at
    BEFORE UPDATE ON processing_jobs
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();

-- Prevent duplicate active processing jobs for the same version and job_type
CREATE UNIQUE INDEX IF NOT EXISTS uq_processing_jobs_active_per_version
    ON processing_jobs (document_version_id, job_type)
    WHERE status IN ('uploaded', 'queued', 'processing');

-- 4. Duplicate Detections (audit trail of SHA-256 checksum matches)
CREATE TABLE IF NOT EXISTS duplicate_detections (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sha256_checksum CHAR(64) NOT NULL CHECK (sha256_checksum ~ '^[a-f0-9]{64}$'),
    existing_document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    existing_version_id UUID NOT NULL,
    attempted_filename TEXT NOT NULL,
    attempted_by UUID NULL,
    resolution TEXT NOT NULL DEFAULT 'rejected'
        CHECK (resolution IN ('rejected', 'linked_existing', 'new_version')),
    detected_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_duplicate_detections_version_same_document
        FOREIGN KEY (existing_document_id, existing_version_id)
        REFERENCES document_versions(document_id, id)
        ON DELETE CASCADE
);

-- 5. Document Audit Logs (immutable governance & lifecycle history)
CREATE TABLE IF NOT EXISTS document_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    document_version_id UUID NULL REFERENCES document_versions(id) ON DELETE SET NULL,
    actor_id UUID NULL,
    actor_email TEXT NULL,
    action TEXT NOT NULL CHECK (action IN (
        'document_created',
        'version_uploaded',
        'version_superseded',
        'processing_queued',
        'processing_started',
        'processing_completed',
        'processing_failed',
        'duplicate_detected',
        'review_updated',
        'ownership_updated'
    )),
    previous_state JSONB NULL,
    new_state JSONB NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Enforce append-only immutability on document_audit_logs
CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'document_audit_logs is append-only and cannot be modified or deleted';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON document_audit_logs;
CREATE TRIGGER trg_audit_logs_immutable
    BEFORE UPDATE OR DELETE ON document_audit_logs
    FOR EACH ROW
    EXECUTE FUNCTION prevent_audit_log_mutation();

DO $$
BEGIN
    REVOKE UPDATE, DELETE ON document_audit_logs FROM PUBLIC;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE UPDATE, DELETE ON document_audit_logs FROM anon;
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE UPDATE, DELETE ON document_audit_logs FROM authenticated;
    END IF;
END $$;

-- Enable Row Level Security (default-deny until explicit policies are defined;
-- backend service_role bypasses RLS)
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE processing_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE duplicate_detections ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_audit_logs ENABLE ROW LEVEL SECURITY;

-- Indexes for common query patterns
CREATE INDEX IF NOT EXISTS idx_documents_review_status
    ON documents (review_status);

CREATE INDEX IF NOT EXISTS idx_documents_department
    ON documents (department);

CREATE INDEX IF NOT EXISTS idx_documents_owner_id
    ON documents (document_owner_id);

CREATE INDEX IF NOT EXISTS idx_documents_created_at
    ON documents (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_document_versions_document_id
    ON document_versions (document_id);

CREATE INDEX IF NOT EXISTS idx_processing_jobs_status
    ON processing_jobs (status);

CREATE INDEX IF NOT EXISTS idx_processing_jobs_version_id
    ON processing_jobs (document_version_id);

CREATE INDEX IF NOT EXISTS idx_duplicate_detections_sha256
    ON duplicate_detections (sha256_checksum);

CREATE INDEX IF NOT EXISTS idx_audit_logs_document_id_created
    ON document_audit_logs (document_id, created_at DESC);
