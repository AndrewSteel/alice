-- PROJ-123: category notification, one-time re-classification marker. Idempotent.
-- Apply: docker exec -i postgres psql -U <user> -d alice -v ON_ERROR_STOP=1 < sql/migrations/2026-12-02_PROJ-123_notification.sql
BEGIN;

-- 26. MAIL IMPORT: one-time re-classification (PROJ-123, category notification)
-- Marker so that the re-classification of all mails runs once only (cursor: resume after a restart).
CREATE TABLE IF NOT EXISTS alice.mail_import_state (
    name        TEXT         PRIMARY KEY,
    cursor      TEXT,
    done_at     TIMESTAMPTZ,
    started_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
ALTER TABLE alice.mail_import_state ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS mail_import_state_all ON alice.mail_import_state;
CREATE POLICY mail_import_state_all ON alice.mail_import_state FOR ALL USING (TRUE) WITH CHECK (TRUE);

COMMIT;
