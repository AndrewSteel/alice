-- PROJ-155: PDF passwords (alice-source-registry). Idempotent.
-- Apply: docker exec -i postgres psql -U <user> -d alice -v ON_ERROR_STOP=1 < sql/migrations/2026-12-18_PROJ-155_pdf_passwords.sql
BEGIN;

-- 27. PDF PASSWORDS (PROJ-155)
-- Passwords of protected PDFs, kept by alice-source-registry. The password is stored encrypted only
-- (Fernet, key from the environment); `fingerprint` is a keyed hash that makes duplicates impossible
-- without plain text in the database.
CREATE TABLE IF NOT EXISTS alice.pdf_passwords (
    id          BIGSERIAL    PRIMARY KEY,
    password_enc TEXT        NOT NULL,
    fingerprint TEXT         NOT NULL UNIQUE,
    label       VARCHAR(100),
    created_by  TEXT,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
-- Which entry decrypted a source last (count per entry; the link goes away with the entry)
CREATE TABLE IF NOT EXISTS alice.source_pdf_passwords (
    source_id   VARCHAR(12)  PRIMARY KEY REFERENCES alice.sources(id) ON DELETE CASCADE,
    password_id BIGINT       NOT NULL REFERENCES alice.pdf_passwords(id) ON DELETE CASCADE,
    updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_source_pdf_passwords_pw ON alice.source_pdf_passwords(password_id);
DO $$
DECLARE
    t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['pdf_passwords', 'source_pdf_passwords'] LOOP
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
