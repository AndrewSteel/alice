-- PROJ-173: targeted rebuild of the securities settlements.
-- Sets stage `classify` back to pending for all already classified `SecuritySettlement` sources only,
-- so they get the new fields. All other sources stay untouched; `manual` fields stay (the register
-- protects them). The stage `database` follows by itself when classify rewrites the frontmatter.
--   docker exec -i postgres psql -U user -d alice < sql/rebuild-security-settlements.sql
UPDATE alice.source_stages ss
   SET state = 'pending', attempts = 0, last_error = NULL, next_retry_at = NULL,
       claim_token = NULL, started_at = NULL
  FROM alice.doc_documents d, alice.sources s
 WHERE d.type = 'SecuritySettlement' AND ss.source_id = d.id AND ss.stage = 'classify'
   AND s.id = ss.source_id AND NOT s.deleted AND s.repo_error IS NULL
   AND ss.state NOT IN ('skipped', 'running', 'pending');
