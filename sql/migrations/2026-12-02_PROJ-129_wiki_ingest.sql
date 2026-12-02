-- PROJ-129: wiki ingest (alice-wiki-ingest). Idempotent.
-- Apply: docker exec -i postgres psql -U <user> -d alice -v ON_ERROR_STOP=1 < sql/migrations/2026-12-02_PROJ-129_wiki_ingest.sql
BEGIN;

-- 25.1 Stage `wiki` also runs again when a source is deleted or comes back (its
-- contributions are removed / written again). Locations change nothing.
UPDATE alice.pipeline_stages SET resets_on_fields = '{deleted}'
 WHERE name = 'wiki' AND resets_on_fields = '{}';

-- 25.2 First start of alice-wiki-ingest: work that became due before it is the backlog
CREATE TABLE IF NOT EXISTS alice.wiki_state (
    id           INTEGER      PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    first_start  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- 25.3 RLS: only the service database user writes this table
ALTER TABLE alice.wiki_state ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS wiki_state_select ON alice.wiki_state;
DROP POLICY IF EXISTS wiki_state_insert ON alice.wiki_state;
DROP POLICY IF EXISTS wiki_state_update ON alice.wiki_state;
DROP POLICY IF EXISTS wiki_state_delete ON alice.wiki_state;
CREATE POLICY wiki_state_select ON alice.wiki_state FOR SELECT USING (TRUE);
CREATE POLICY wiki_state_insert ON alice.wiki_state FOR INSERT WITH CHECK (TRUE);
CREATE POLICY wiki_state_update ON alice.wiki_state FOR UPDATE USING (TRUE);
CREATE POLICY wiki_state_delete ON alice.wiki_state FOR DELETE USING (TRUE);
COMMIT;
