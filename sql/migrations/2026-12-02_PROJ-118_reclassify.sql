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
