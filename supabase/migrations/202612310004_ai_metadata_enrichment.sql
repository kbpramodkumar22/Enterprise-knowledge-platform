-- Enterprise AI Knowledge Platform
-- AI Metadata Enrichment table, constraints, RLS, and atomic persistence RPC.
-- Note: Do not apply automatically without explicit authorization.

CREATE TABLE IF NOT EXISTS document_enrichments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    document_version_id UUID NOT NULL,
    processing_job_id UUID NULL REFERENCES processing_jobs(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN (
            'pending',
            'queued',
            'processing',
            'completed',
            'failed',
            'skipped_low_quality'
        )),
    provider TEXT NOT NULL CHECK (provider IN ('gemini', 'claude')),
    model TEXT NOT NULL,
    extraction_quality_percentage NUMERIC(5, 2) NULL
        CHECK (extraction_quality_percentage >= 0 AND extraction_quality_percentage <= 100),
    metadata JSONB NULL,
    token_usage JSONB NULL,
    latency_ms INTEGER NULL CHECK (latency_ms >= 0),
    error_message TEXT NULL,
    triggered_by UUID NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_enrichments_version_same_document
        FOREIGN KEY (document_id, document_version_id)
        REFERENCES document_versions(document_id, id)
        ON DELETE CASCADE
);

DROP TRIGGER IF EXISTS trg_document_enrichments_updated_at ON document_enrichments;
CREATE TRIGGER trg_document_enrichments_updated_at
    BEFORE UPDATE ON document_enrichments
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();

-- Prevent duplicate active, completed, or skipped enrichment runs per version
CREATE UNIQUE INDEX IF NOT EXISTS uq_document_enrichments_active_or_done
    ON document_enrichments (document_version_id)
    WHERE status IN ('pending', 'queued', 'processing', 'completed', 'skipped_low_quality');

CREATE INDEX IF NOT EXISTS idx_document_enrichments_document_id
    ON document_enrichments (document_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_document_enrichments_status
    ON document_enrichments (status);

-- Enable Row Level Security (default-deny for anon/authenticated; service_role bypasses)
ALTER TABLE document_enrichments ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE document_enrichments TO service_role;
    END IF;
END $$;

-- Atomic RPC to persist validated AI metadata without overwriting approved human metadata
CREATE OR REPLACE FUNCTION save_ai_enrichment_result_atomic(
    p_enrichment_id UUID,
    p_status TEXT,
    p_metadata JSONB DEFAULT NULL,
    p_token_usage JSONB DEFAULT NULL,
    p_latency_ms INTEGER DEFAULT NULL,
    p_error_message TEXT DEFAULT NULL,
    p_actor_id UUID DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_enrich document_enrichments%ROWTYPE;
    v_doc documents%ROWTYPE;
    v_keywords TEXT[];
BEGIN
    SELECT *
    INTO v_enrich
    FROM document_enrichments
    WHERE id = p_enrichment_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN jsonb_build_object('status', 'not_found');
    END IF;

    SELECT *
    INTO v_doc
    FROM documents
    WHERE id = v_enrich.document_id
    FOR UPDATE;

    UPDATE document_enrichments
    SET
        status = p_status,
        metadata = COALESCE(p_metadata, metadata),
        token_usage = COALESCE(p_token_usage, token_usage),
        latency_ms = COALESCE(p_latency_ms, latency_ms),
        error_message = p_error_message
    WHERE id = p_enrichment_id
    RETURNING * INTO v_enrich;

    -- Only populate empty descriptive suggestions on unapproved documents;
    -- never overwrite human-approved metadata or modify review_status/ownership.
    IF p_status = 'completed' AND p_metadata IS NOT NULL AND v_doc.review_status <> 'approved' THEN
        SELECT COALESCE(ARRAY(SELECT jsonb_array_elements_text(p_metadata->'keywords')), '{}')
        INTO v_keywords;

        UPDATE documents
        SET
            title = COALESCE(documents.title, p_metadata->>'title'),
            document_type = COALESCE(documents.document_type, p_metadata->>'document_type'),
            subject = COALESCE(documents.subject, p_metadata->>'primary_category'),
            summary = COALESCE(documents.summary, p_metadata->>'short_summary'),
            keywords = CASE
                WHEN COALESCE(array_length(documents.keywords, 1), 0) = 0 THEN v_keywords
                ELSE documents.keywords
            END,
            language = COALESCE(documents.language, p_metadata->>'language'),
            department = COALESCE(documents.department, p_metadata->>'department_suggestion')
        WHERE id = v_doc.id;
    END IF;

    IF p_status IN ('completed', 'failed', 'skipped_low_quality') THEN
        INSERT INTO document_audit_logs (
            document_id,
            document_version_id,
            actor_id,
            action,
            new_state,
            metadata
        ) VALUES (
            v_enrich.document_id,
            v_enrich.document_version_id,
            p_actor_id,
            CASE WHEN p_status = 'failed' THEN 'processing_failed' ELSE 'processing_completed' END,
            jsonb_build_object(
                'enrichment_status', p_status,
                'provider', v_enrich.provider,
                'model', v_enrich.model
            ),
            jsonb_build_object(
                'job_type', 'ai_enrichment',
                'enrichment_id', v_enrich.id,
                'error_message', p_error_message
            )
        );
    END IF;

    RETURN jsonb_build_object('status', 'updated', 'enrichment', to_jsonb(v_enrich));
END;
$$;

DO $$
BEGIN
    REVOKE ALL ON FUNCTION save_ai_enrichment_result_atomic(UUID, TEXT, JSONB, JSONB, INTEGER, TEXT, UUID) FROM PUBLIC;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION save_ai_enrichment_result_atomic(UUID, TEXT, JSONB, JSONB, INTEGER, TEXT, UUID) FROM anon;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON FUNCTION save_ai_enrichment_result_atomic(UUID, TEXT, JSONB, JSONB, INTEGER, TEXT, UUID) FROM authenticated;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION save_ai_enrichment_result_atomic(UUID, TEXT, JSONB, JSONB, INTEGER, TEXT, UUID) TO service_role;
    END IF;
END $$;
