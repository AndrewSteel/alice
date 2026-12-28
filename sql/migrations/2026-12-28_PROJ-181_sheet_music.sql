-- PROJ-181: sheet music recognition: result per source (trial run, exclusion, release). Idempotent.
CREATE TABLE IF NOT EXISTS alice.sheet_music_scan (
    source_id     VARCHAR(12)  PRIMARY KEY,
    file_hash     VARCHAR(128),                     -- hash of the original when it was looked at; another hash = result void
    verdict       TEXT         CHECK (verdict IN ('sheet', 'not_sheet', 'no_candidate')),
    details       JSONB,                            -- recognised details, model, file name
    old_title     TEXT,
    new_title     TEXT,
    pages_removed INTEGER,
    pages_kept    INTEGER,
    excluded      BOOLEAN      NOT NULL DEFAULT FALSE,
    attempts      INTEGER      NOT NULL DEFAULT 0,
    last_error    TEXT,
    scanned_at    TIMESTAMPTZ,
    rewritten_at  TIMESTAMPTZ,
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_sheet_music_scan_sheet ON alice.sheet_music_scan(source_id) WHERE verdict = 'sheet';
ALTER TABLE alice.sheet_music_scan ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sheet_music_scan_all ON alice.sheet_music_scan;
CREATE POLICY sheet_music_scan_all ON alice.sheet_music_scan FOR ALL USING (TRUE) WITH CHECK (TRUE);
-- markers of the trial run (`sheet_music_scan`) and of the release (`sheet_music_release`)
CREATE TABLE IF NOT EXISTS alice.text_extraction_state (
    name        TEXT         PRIMARY KEY,
    cursor      TEXT,
    done_at     TIMESTAMPTZ,
    started_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
