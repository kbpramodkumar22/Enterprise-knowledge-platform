-- Enterprise AI Knowledge Platform
-- Atomic PostgreSQL RPC function for document review and approval workflow.

CREATE OR REPLACE FUNCTION transition_review_status_atomic(
    p_document_id UUID,
    p_target_status TEXT,
    p_reviewer_id UUID DEFAULT NULL,
    p_reviewer_email TEXT DEFAULT NULL,
    p_review_notes TEXT DEFAULT NULL
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_doc documents%ROWTYPE;
    v_prev_status TEXT;
    v_allowed BOOLEAN := FALSE;
BEGIN
    SELECT *
    INTO v_doc
    FROM documents
    WHERE id = p_document_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN jsonb_build_object('status', 'not_found');
    END IF;

    v_prev_status := v_doc.review_status;

    v_allowed := CASE
        WHEN v_prev_status = 'pending_review' AND p_target_status = 'in_review' THEN TRUE
        WHEN v_prev_status = 'in_review' AND p_target_status IN ('approved', 'rejected') THEN TRUE
        WHEN v_prev_status = 'rejected' AND p_target_status = 'in_review' THEN TRUE
        WHEN v_prev_status = 'approved' AND p_target_status = 'archived' THEN TRUE
        ELSE FALSE
    END;

    IF NOT v_allowed THEN
        RETURN jsonb_build_object(
            'status', 'invalid_transition',
            'current_status', v_prev_status
        );
    END IF;

    UPDATE documents
    SET
        review_status = p_target_status,
        reviewed_by = CASE
            WHEN p_target_status IN ('approved', 'rejected') THEN p_reviewer_id
            ELSE reviewed_by
        END,
        reviewed_at = CASE
            WHEN p_target_status IN ('approved', 'rejected') THEN NOW()
            ELSE reviewed_at
        END,
        review_notes = COALESCE(p_review_notes, review_notes)
    WHERE id = p_document_id
    RETURNING * INTO v_doc;

    INSERT INTO document_audit_logs (
        document_id,
        document_version_id,
        actor_id,
        actor_email,
        action,
        previous_state,
        new_state,
        metadata
    ) VALUES (
        v_doc.id,
        v_doc.current_version_id,
        p_reviewer_id,
        p_reviewer_email,
        'review_updated',
        jsonb_build_object('review_status', v_prev_status),
        jsonb_build_object('review_status', p_target_status),
        CASE
            WHEN p_review_notes IS NOT NULL THEN jsonb_build_object('review_notes', p_review_notes)
            ELSE '{}'::jsonb
        END
    );

    RETURN jsonb_build_object('status', 'updated', 'document', to_jsonb(v_doc));
END;
$$;

DO $$
BEGIN
    REVOKE ALL ON FUNCTION transition_review_status_atomic(UUID, TEXT, UUID, TEXT, TEXT) FROM PUBLIC;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
        REVOKE ALL ON FUNCTION transition_review_status_atomic(UUID, TEXT, UUID, TEXT, TEXT) FROM anon;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
        REVOKE ALL ON FUNCTION transition_review_status_atomic(UUID, TEXT, UUID, TEXT, TEXT) FROM authenticated;
    END IF;

    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
        GRANT EXECUTE ON FUNCTION transition_review_status_atomic(UUID, TEXT, UUID, TEXT, TEXT) TO service_role;
    END IF;
END $$;
