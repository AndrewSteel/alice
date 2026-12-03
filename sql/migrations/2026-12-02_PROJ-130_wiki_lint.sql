-- PROJ-130: nightly wiki lint (alice-wiki-ingest). Idempotent.
-- Apply: docker exec -i postgres psql -U <user> -d alice -v ON_ERROR_STOP=1 < sql/migrations/2026-12-02_PROJ-130_wiki_lint.sql
BEGIN;

-- 25.4 Nightly wiki lint (PROJ-130): which page content the LLM part has checked (a page whose
-- content hash differs, or that is missing here, is "pending"), and the last run for the status endpoint
CREATE TABLE IF NOT EXISTS alice.wiki_lint_pages (
    page_id      TEXT         PRIMARY KEY,
    checked_hash TEXT         NOT NULL,
    checked_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE TABLE IF NOT EXISTS alice.wiki_lint_state (
    id        INTEGER      PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    last_run  JSONB        NOT NULL,
    saved_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['wiki_lint_pages', 'wiki_lint_state'] LOOP
        EXECUTE format('ALTER TABLE alice.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS %I_select ON alice.%I', t, t);
        EXECUTE format('DROP POLICY IF EXISTS %I_insert ON alice.%I', t, t);
        EXECUTE format('DROP POLICY IF EXISTS %I_update ON alice.%I', t, t);
        EXECUTE format('DROP POLICY IF EXISTS %I_delete ON alice.%I', t, t);
        EXECUTE format('CREATE POLICY %I_select ON alice.%I FOR SELECT USING (TRUE)', t, t);
        EXECUTE format('CREATE POLICY %I_insert ON alice.%I FOR INSERT WITH CHECK (TRUE)', t, t);
        EXECUTE format('CREATE POLICY %I_update ON alice.%I FOR UPDATE USING (TRUE)', t, t);
        EXECUTE format('CREATE POLICY %I_delete ON alice.%I FOR DELETE USING (TRUE)', t, t);
    END LOOP;
END $$;

COMMIT;
