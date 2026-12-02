-- PROJ-118 (Nachschärfung, #36): one-time re-classification of all documents. Idempotent: the marker
-- makes a second run do nothing.
-- Apply AFTER the new alice-document-classify is running, so the stricter rules apply to the re-run.
--
-- All documents with classify = done go back to pending, flagged as rebuild work (rebuild_run = 0, a
-- placeholder without a run): the register hands out normal work (new documents) first and the
-- classifier writes rebuild work in batch commits. A document in work (running) or in retry is left
-- alone: it is classified with the new rules anyway. Frontmatter fields in `manual` stay protected by
-- the register's write path. database/rag/wiki follow through the existing reset rules (type/fields change).
BEGIN;

CREATE TABLE IF NOT EXISTS alice.schema_markers (
    name       TEXT        PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE alice.schema_markers ENABLE ROW LEVEL SECURITY;
DO $$
DECLARE
    t TEXT := 'schema_markers';
BEGIN
    EXECUTE format('DROP POLICY IF EXISTS %I_select ON alice.%I', t, t);
    EXECUTE format('DROP POLICY IF EXISTS %I_insert ON alice.%I', t, t);
    EXECUTE format('DROP POLICY IF EXISTS %I_update ON alice.%I', t, t);
    EXECUTE format('DROP POLICY IF EXISTS %I_delete ON alice.%I', t, t);
    EXECUTE format('CREATE POLICY %I_select ON alice.%I FOR SELECT USING (TRUE)', t, t);
    EXECUTE format('CREATE POLICY %I_insert ON alice.%I FOR INSERT WITH CHECK (TRUE)', t, t);
    EXECUTE format('CREATE POLICY %I_update ON alice.%I FOR UPDATE USING (TRUE)', t, t);
    EXECUTE format('CREATE POLICY %I_delete ON alice.%I FOR DELETE USING (TRUE)', t, t);
END $$;

WITH marker AS (
    INSERT INTO alice.schema_markers (name) VALUES ('PROJ-118-reclassify-2026-12-02')
    ON CONFLICT DO NOTHING
    RETURNING name
)
UPDATE alice.source_stages ss
   SET state = 'pending', attempts = 0, last_error = NULL, next_retry_at = NULL,
       claim_token = NULL, started_at = NULL, rebuild_run = 0
  FROM alice.sources s
 WHERE s.id = ss.source_id AND ss.stage = 'classify' AND ss.state = 'done'
   AND s.kind = 'document' AND NOT s.deleted AND s.repo_error IS NULL
   AND EXISTS (SELECT 1 FROM marker);

COMMIT;
