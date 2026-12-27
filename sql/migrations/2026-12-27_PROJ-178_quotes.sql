-- PROJ-178: tables of the quote service. Idempotent.
BEGIN;

-- Last known current price per ISIN (also the 15-minute cache: fetched_at) ...
CREATE TABLE IF NOT EXISTS alice.quote_current (
    isin        TEXT PRIMARY KEY,
    price       NUMERIC     NOT NULL CHECK (price > 0),
    currency    TEXT        NOT NULL,
    quoted_at   TIMESTAMPTZ,
    change_abs  NUMERIC,
    change_pct  NUMERIC,
    name        TEXT,
    source      TEXT        NOT NULL,
    fetched_at  TIMESTAMPTZ NOT NULL
);

-- ... and closing prices per ISIN and reference date. status: price (kept forever),
-- no_price / unknown_isin (remembered 24 h, see checked_at).
CREATE TABLE IF NOT EXISTS alice.quote_close (
    isin        TEXT        NOT NULL,
    quote_date  DATE        NOT NULL,
    status      TEXT        NOT NULL CHECK (status IN ('price', 'no_price', 'unknown_isin')),
    price       NUMERIC,
    currency    TEXT,
    price_date  DATE,
    source      TEXT        NOT NULL,
    checked_at  TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (isin, quote_date),
    CHECK (status <> 'price' OR (price > 0 AND currency IS NOT NULL AND price_date IS NOT NULL))
);

DO $$
DECLARE t TEXT;
BEGIN
    FOREACH t IN ARRAY ARRAY['quote_current', 'quote_close'] LOOP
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
