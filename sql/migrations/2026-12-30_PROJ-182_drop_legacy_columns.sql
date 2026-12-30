-- PROJ-182: drop the unused legacy columns of alice.dms_watched_folders (and the index on sort_order).
-- Idempotent. Apply AFTER alice-dms-folder-api runs the new code (it never reads or writes the columns).
--   docker exec -i postgres psql -U user -d alice -v ON_ERROR_STOP=1 < sql/migrations/2026-12-30_PROJ-182_drop_legacy_columns.sql
BEGIN;
DROP INDEX IF EXISTS alice.idx_dms_watched_folders_sort_order;
ALTER TABLE alice.dms_watched_folders DROP COLUMN IF EXISTS suggested_type;
ALTER TABLE alice.dms_watched_folders DROP COLUMN IF EXISTS sort_order;
COMMIT;
