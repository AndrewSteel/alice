-- PROJ-117: marker of the one-time re-read of OCR documents (idempotent)
CREATE TABLE IF NOT EXISTS alice.text_extraction_state (
    name        TEXT         PRIMARY KEY,
    cursor      TEXT,
    done_at     TIMESTAMPTZ,
    started_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
ALTER TABLE alice.text_extraction_state ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS text_extraction_state_all ON alice.text_extraction_state;
CREATE POLICY text_extraction_state_all ON alice.text_extraction_state FOR ALL USING (TRUE) WITH CHECK (TRUE);
