-- PROJ-127: RAG index from the source markdown (alice-rag-index). Idempotent.
-- Apply: docker exec -i postgres psql -U <user> -d alice -v ON_ERROR_STOP=1 < sql/migrations/2026-11-30_PROJ-127_rag_index.sql
BEGIN;
-- 24.1 Stage `rag` also runs again when a source is deleted or comes back (its
-- chunks are removed / written again) and when a further parent mail is added
-- (`parents` is metadata of every chunk). Locations change nothing.
UPDATE alice.pipeline_stages SET resets_on_fields = '{deleted,parents}'
 WHERE name = 'rag' AND resets_on_fields = '{}';

-- 24.2 First start of alice-rag-index: work that became due before it is the backlog
CREATE TABLE IF NOT EXISTS alice.rag_state (
    id           INTEGER      PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    first_start  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- Claims of new work before the backlog filter on the time the stage became due
CREATE INDEX IF NOT EXISTS idx_source_stages_stage_updated ON alice.source_stages(stage, updated_at)
    WHERE state IN ('pending', 'failed');

-- 24.3 RLS: only the service database user writes this table
ALTER TABLE alice.rag_state ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS rag_state_select ON alice.rag_state;
DROP POLICY IF EXISTS rag_state_insert ON alice.rag_state;
DROP POLICY IF EXISTS rag_state_update ON alice.rag_state;
DROP POLICY IF EXISTS rag_state_delete ON alice.rag_state;
CREATE POLICY rag_state_select ON alice.rag_state FOR SELECT USING (TRUE);
CREATE POLICY rag_state_insert ON alice.rag_state FOR INSERT WITH CHECK (TRUE);
CREATE POLICY rag_state_update ON alice.rag_state FOR UPDATE USING (TRUE);
CREATE POLICY rag_state_delete ON alice.rag_state FOR DELETE USING (TRUE);

COMMIT;
