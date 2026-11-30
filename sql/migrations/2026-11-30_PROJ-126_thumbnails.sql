-- PROJ-126: Thumbnails from the new ETL (alice-thumbnails; register stage thumbnail). Idempotent.
BEGIN;

-- ============================================================
-- 23. THUMBNAILS FROM THE NEW ETL (PROJ-126)
-- ============================================================
-- alice-thumbnails renders one 400x400 JPEG per source (kinds document, image,
-- email) into its own storage folder (stage `thumbnail`). Mails get a new card
-- when their subject (`title`) or content part changes; documents and images
-- keep their thumbnail when extraction/classification changes title or content.

-- 23.1 resets_on_fields optionally only for some kinds (empty = all kinds)
ALTER TABLE alice.pipeline_stages ADD COLUMN IF NOT EXISTS reset_kinds TEXT[] NOT NULL DEFAULT '{}';
UPDATE alice.pipeline_stages SET resets_on_fields = '{title,content}', reset_kinds = '{email}'
 WHERE name = 'thumbnail' AND resets_on_fields = '{}';

-- 23.2 First start of alice-thumbnails: sources registered before it are the backlog
CREATE TABLE IF NOT EXISTS alice.thumbnail_state (
    id           INTEGER      PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    first_start  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- 23.3 RLS: only the service database user writes this table
ALTER TABLE alice.thumbnail_state ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS thumbnail_state_select ON alice.thumbnail_state;
DROP POLICY IF EXISTS thumbnail_state_insert ON alice.thumbnail_state;
DROP POLICY IF EXISTS thumbnail_state_update ON alice.thumbnail_state;
DROP POLICY IF EXISTS thumbnail_state_delete ON alice.thumbnail_state;
CREATE POLICY thumbnail_state_select ON alice.thumbnail_state FOR SELECT USING (TRUE);
CREATE POLICY thumbnail_state_insert ON alice.thumbnail_state FOR INSERT WITH CHECK (TRUE);
CREATE POLICY thumbnail_state_update ON alice.thumbnail_state FOR UPDATE USING (TRUE);
CREATE POLICY thumbnail_state_delete ON alice.thumbnail_state FOR DELETE USING (TRUE);

COMMIT;
