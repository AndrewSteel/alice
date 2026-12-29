-- PROJ-117: the one-time re-extraction of 2026-12-02 set stages that never run for a source kind
-- (`locate` for documents) to pending; no service ever claims them. Back to skipped.
-- Idempotent: a second run changes 0 rows.
UPDATE alice.source_stages ss
   SET state = 'skipped', attempts = 0, last_error = NULL, next_retry_at = NULL,
       claim_token = NULL, started_at = NULL, rebuild_run = NULL
  FROM alice.pipeline_stages ps, alice.sources s
 WHERE ps.name = ss.stage AND s.id = ss.source_id
   AND s.kind = ANY(ps.skip_kinds) AND ss.state = 'pending';
