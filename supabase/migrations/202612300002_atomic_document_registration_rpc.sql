-- Enterprise AI Knowledge Platform
-- Atomic PostgreSQL RPC functions for multi-table document registration,
-- version supersession, and optimistic-locking processing job transitions.

-- 1. Atomic new document + v1 version + processing job + audit log registration
CREATE OR REPLACE FUNCTION register_new_document_atomic(
    p_original_filename TEXT,
    p_stored_filename TEXT,
    p_storage_bucket TEXT,
    p_storage_path TEXT,
    p_file_format TEXT,
    p_mime_type TEXT,
    p_size_bytes BIGINT,
    p_sha256_checksum TEXT,
    p_department TEXT DEFAULT NULL,
    p_uploader_id UUID DEFAULT NULL,
    p_uploader_email TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_checksum CHAR(64) := LOWER(TRIM(p_sha256_checksum));
    v_existing document_versions%ROWTYPE;
    v_doc documents%ROWTYPE;
    v_ver document_versions%ROWTYPE;
    v_job processing_jobs%ROWTYPE;
BEGIN
    SELECT *
    INTO v_existing
    FROM document_versions
    WHERE sha256_checksum = v_checksum
      AND is_current = TRUE
    LIMIT 1;

    IF FOUND THEN
        INSERT INTO duplicate_detections (
            sha256_checksum, existing_document_id, existing_version_id,
            attempted_filename, attempted_by, resolution
        ) VALUES (
            v_checksum, v_existing.document_id, v_existing.id,
            p_original_filename, p_uploader_id, 'rejected'
        );

        INSERT INTO document_audit_logs (
            document_id, document_version_id, actor_id, actor_email,
            action, metadata
        ) VALUES (
            v_existing.document_id, v_existing.id, p_uploader_id, p_uploader_email,
            'duplicate_detected',
            jsonb_build_object('attempted_filename', p_original_filename, 'sha256', v_checksum)
        );

        RETURN jsonb_build_object(
            'status', 'duplicate',
            'existing_version', to_jsonb(v_existing)
        );
    END IF;

    INSERT INTO documents (
        department, uploader_id, uploader_email, document_owner_id
    ) VALUES (
        p_department, p_uploader_id, p_uploader_email, p_uploader_id
    )
    RETURNING * INTO v_doc;

    INSERT INTO document_versions (
        document_id, version_number, is_current,
        original_filename, stored_filename, storage_bucket, storage_path,
        file_format, mime_type, size_bytes, sha256_checksum,
        uploaded_by, uploader_email
    ) VALUES (
        v_doc.id, 1, TRUE,
        p_original_filename, p_stored_filename, p_storage_bucket, p_storage_path,
        p_file_format, p_mime_type, p_size_bytes, v_checksum,
        p_uploader_id, p_uploader_email
    )
    RETURNING * INTO v_ver;

    UPDATE documents
    SET current_version_id = v_ver.id
    WHERE id = v_doc.id
    RETURNING * INTO v_doc;

    INSERT INTO processing_jobs (
        document_id, document_version_id, status
    ) VALUES (
        v_doc.id, v_ver.id, 'uploaded'
    )
    RETURNING * INTO v_job;

    INSERT INTO document_audit_logs (
        document_id, document_version_id, actor_id, actor_email,
        action, new_state
    ) VALUES (
        v_doc.id, v_ver.id, p_uploader_id, p_uploader_email,
        'document_created',
        jsonb_build_object('version_number', 1, 'review_status', v_doc.review_status)
    );

    RETURN jsonb_build_object(
        'status', 'created',
        'document', to_jsonb(v_doc),
        'version', to_jsonb(v_ver),
        'job', to_jsonb(v_job)
    );
EXCEPTION
    WHEN unique_violation THEN
        SELECT *
        INTO v_existing
        FROM document_versions
        WHERE sha256_checksum = v_checksum
          AND is_current = TRUE
        LIMIT 1;

        IF FOUND THEN
            RETURN jsonb_build_object(
                'status', 'duplicate',
                'existing_version', to_jsonb(v_existing)
            );
        END IF;
        RAISE;
END;
$$;

-- 2. Atomic new version + supersession + processing job + audit log registration
CREATE OR REPLACE FUNCTION register_new_version_atomic(
    p_document_id UUID,
    p_original_filename TEXT,
    p_stored_filename TEXT,
    p_storage_bucket TEXT,
    p_storage_path TEXT,
    p_file_format TEXT,
    p_mime_type TEXT,
    p_size_bytes BIGINT,
    p_sha256_checksum TEXT,
    p_uploader_id UUID DEFAULT NULL,
    p_uploader_email TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_checksum CHAR(64) := LOWER(TRIM(p_sha256_checksum));
    v_doc documents%ROWTYPE;
    v_existing document_versions%ROWTYPE;
    v_current document_versions%ROWTYPE;
    v_next_num INTEGER := 1;
    v_ver document_versions%ROWTYPE;
    v_job processing_jobs%ROWTYPE;
BEGIN
    SELECT *
    INTO v_doc
    FROM documents
    WHERE id = p_document_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN jsonb_build_object('status', 'not_found');
    END IF;

    SELECT *
    INTO v_existing
    FROM document_versions
    WHERE sha256_checksum = v_checksum
      AND is_current = TRUE
    LIMIT 1;

    IF FOUND THEN
        INSERT INTO duplicate_detections (
            sha256_checksum, existing_document_id, existing_version_id,
            attempted_filename, attempted_by, resolution
        ) VALUES (
            v_checksum, v_existing.document_id, v_existing.id,
            p_original_filename, p_uploader_id, 'rejected'
        );

        INSERT INTO document_audit_logs (
            document_id, document_version_id, actor_id, actor_email,
            action, metadata
        ) VALUES (
            v_existing.document_id, v_existing.id, p_uploader_id, p_uploader_email,
            'duplicate_detected',
            jsonb_build_object('attempted_filename', p_original_filename, 'sha256', v_checksum)
        );

        RETURN jsonb_build_object(
            'status', 'duplicate',
            'existing_version', to_jsonb(v_existing)
        );
    END IF;

    SELECT *
    INTO v_current
    FROM document_versions
    WHERE document_id = p_document_id
      AND is_current = TRUE
    LIMIT 1;

    IF FOUND THEN
        v_next_num := v_current.version_number + 1;

        UPDATE document_versions
        SET is_current = FALSE
        WHERE id = v_current.id;

        INSERT INTO document_audit_logs (
            document_id, document_version_id, actor_id, actor_email,
            action, previous_state, new_state
        ) VALUES (
            p_document_id, v_current.id, p_uploader_id, p_uploader_email,
            'version_superseded',
            jsonb_build_object('is_current', TRUE, 'version_number', v_current.version_number),
            jsonb_build_object('is_current', FALSE, 'superseded_by_version', v_next_num)
        );
    END IF;

    INSERT INTO document_versions (
        document_id, version_number, supersedes_version_id, is_current,
        original_filename, stored_filename, storage_bucket, storage_path,
        file_format, mime_type, size_bytes, sha256_checksum,
        uploaded_by, uploader_email
    ) VALUES (
        p_document_id, v_next_num, v_current.id, TRUE,
        p_original_filename, p_stored_filename, p_storage_bucket, p_storage_path,
        p_file_format, p_mime_type, p_size_bytes, v_checksum,
        p_uploader_id, p_uploader_email
    )
    RETURNING * INTO v_ver;

    UPDATE documents
    SET current_version_id = v_ver.id
    WHERE id = p_document_id
    RETURNING * INTO v_doc;

    INSERT INTO processing_jobs (
        document_id, document_version_id, status
    ) VALUES (
        p_document_id, v_ver.id, 'uploaded'
    )
    RETURNING * INTO v_job;

    INSERT INTO document_audit_logs (
        document_id, document_version_id, actor_id, actor_email,
        action, new_state
    ) VALUES (
        p_document_id, v_ver.id, p_uploader_id, p_uploader_email,
        'version_uploaded',
        jsonb_build_object('version_number', v_next_num)
    );

    RETURN jsonb_build_object(
        'status', 'created',
        'document', to_jsonb(v_doc),
        'version', to_jsonb(v_ver),
        'job', to_jsonb(v_job)
    );
END;
$$;

-- 3. Atomic processing job transition with optimistic locking and audit logging
CREATE OR REPLACE FUNCTION transition_processing_job_atomic(
    p_job_id UUID,
    p_expected_status TEXT,
    p_target_status TEXT,
    p_increment_attempt BOOLEAN DEFAULT FALSE,
    p_started_at TIMESTAMPTZ DEFAULT NULL,
    p_completed_at TIMESTAMPTZ DEFAULT NULL,
    p_error_message TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_prev processing_jobs%ROWTYPE;
    v_job processing_jobs%ROWTYPE;
    v_action TEXT;
BEGIN
    SELECT * INTO v_prev FROM processing_jobs WHERE id = p_job_id;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('status', 'not_found');
    END IF;

    UPDATE processing_jobs
    SET
        status = p_target_status,
        attempt_count = attempt_count + CASE WHEN p_increment_attempt THEN 1 ELSE 0 END,
        started_at = COALESCE(p_started_at, started_at),
        completed_at = COALESCE(p_completed_at, completed_at),
        error_message = p_error_message
    WHERE id = p_job_id
      AND status = p_expected_status
    RETURNING * INTO v_job;

    IF NOT FOUND THEN
        RETURN jsonb_build_object('status', 'conflict');
    END IF;

    v_action := CASE p_target_status
        WHEN 'queued' THEN 'processing_queued'
        WHEN 'processing' THEN 'processing_started'
        WHEN 'completed' THEN 'processing_completed'
        WHEN 'failed' THEN 'processing_failed'
        ELSE NULL
    END;

    IF v_action IS NOT NULL THEN
        INSERT INTO document_audit_logs (
            document_id, document_version_id, action,
            previous_state, new_state, metadata
        ) VALUES (
            v_job.document_id,
            v_job.document_version_id,
            v_action,
            jsonb_build_object('status', v_prev.status, 'attempt_count', v_prev.attempt_count),
            jsonb_build_object('status', v_job.status, 'attempt_count', v_job.attempt_count),
            CASE
                WHEN p_error_message IS NOT NULL THEN jsonb_build_object('error_message', p_error_message)
                ELSE '{}'::jsonb
            END
        );
    END IF;

    RETURN jsonb_build_object('status', 'updated', 'job', to_jsonb(v_job));
END;
$$;

-- Restrict RPC execution strictly to service_role
DO $$
BEGIN
    REVOKE ALL ON FUNCTION register_new_document_atomic(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT, TEXT, UUID, TEXT) FROM PUBLIC;
    REVOKE ALL ON FUNCTION register_new_version_atomic(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT, UUID, TEXT) FROM PUBLIC;
    REVOKE ALL ON FUNCTION transition_processing_job_atomic(UUID, TEXT, TEXT, BOOLEAN, TIMESTAMPTZ, TIMESTAMPTZ, TEXT) FROM PUBLIC;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION register_new_document_atomic(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT, TEXT, UUID, TEXT) FROM anon;
        REVOKE ALL ON FUNCTION register_new_version_atomic(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT, UUID, TEXT) FROM anon;
        REVOKE ALL ON FUNCTION transition_processing_job_atomic(UUID, TEXT, TEXT, BOOLEAN, TIMESTAMPTZ, TIMESTAMPTZ, TEXT) FROM anon;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON FUNCTION register_new_document_atomic(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT, TEXT, UUID, TEXT) FROM authenticated;
        REVOKE ALL ON FUNCTION register_new_version_atomic(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT, UUID, TEXT) FROM authenticated;
        REVOKE ALL ON FUNCTION transition_processing_job_atomic(UUID, TEXT, TEXT, BOOLEAN, TIMESTAMPTZ, TIMESTAMPTZ, TEXT) FROM authenticated;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION register_new_document_atomic(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT, TEXT, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION register_new_version_atomic(UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, BIGINT, TEXT, UUID, TEXT) TO service_role;
        GRANT EXECUTE ON FUNCTION transition_processing_job_atomic(UUID, TEXT, TEXT, BOOLEAN, TIMESTAMPTZ, TIMESTAMPTZ, TEXT) TO service_role;
    END IF;
END $$;
