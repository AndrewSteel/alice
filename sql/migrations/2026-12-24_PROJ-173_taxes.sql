-- PROJ-173 revision (2026-12-24): taxes, advance lump sum, cancelled order number.
-- Apply on its own:  docker exec -i postgres psql -U user -d alice < sql/migrations/2026-12-24_PROJ-173_taxes.sql
-- Requires the PROJ-173 tables from sql/init-schema.sql section 28 (first deploy).
-- After it: sql/rebuild-security-settlements.sql
ALTER TABLE alice.doc_security_settlements ADD COLUMN IF NOT EXISTS dividend_per_unit_exempt  NUMERIC;
ALTER TABLE alice.doc_security_settlements ADD COLUMN IF NOT EXISTS dividend_exempt_currency  TEXT;
ALTER TABLE alice.doc_security_settlements ADD COLUMN IF NOT EXISTS cancelled_order_number    TEXT;

ALTER TABLE alice.fin_transactions ADD COLUMN IF NOT EXISTS dividend_per_unit_exempt  NUMERIC;
ALTER TABLE alice.fin_transactions ADD COLUMN IF NOT EXISTS dividend_exempt_currency  TEXT;
ALTER TABLE alice.fin_transactions ADD COLUMN IF NOT EXISTS cancelled_order_number    TEXT;
ALTER TABLE alice.fin_transactions DROP CONSTRAINT IF EXISTS fin_transactions_action_check;
ALTER TABLE alice.fin_transactions ADD CONSTRAINT fin_transactions_action_check
    CHECK (action IN ('buy', 'sell', 'reinvest', 'dividend', 'cancellation', 'advance_lump_sum'));

-- Taxes of a transaction, apart from the fees. tax_type: capital_gains_tax, solidarity_surcharge,
-- church_tax, foreign_withholding_tax or the original wording; rate in percent; amount positive,
-- negative only for an explicit refund.
CREATE TABLE IF NOT EXISTS alice.fin_taxes (
    transaction_id  BIGINT  NOT NULL REFERENCES alice.fin_transactions(id) ON DELETE CASCADE,
    position        INTEGER NOT NULL CHECK (position >= 1),
    tax_type        TEXT,
    rate            NUMERIC,
    amount          NUMERIC NOT NULL,
    currency        TEXT,
    PRIMARY KEY (transaction_id, position)
);
CREATE INDEX IF NOT EXISTS idx_fin_taxes_type ON alice.fin_taxes(tax_type);

ALTER TABLE alice.fin_taxes ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS fin_taxes_select ON alice.fin_taxes;
DROP POLICY IF EXISTS fin_taxes_insert ON alice.fin_taxes;
DROP POLICY IF EXISTS fin_taxes_update ON alice.fin_taxes;
DROP POLICY IF EXISTS fin_taxes_delete ON alice.fin_taxes;
CREATE POLICY fin_taxes_select ON alice.fin_taxes FOR SELECT USING (TRUE);
CREATE POLICY fin_taxes_insert ON alice.fin_taxes FOR INSERT WITH CHECK (TRUE);
CREATE POLICY fin_taxes_update ON alice.fin_taxes FOR UPDATE USING (TRUE);
CREATE POLICY fin_taxes_delete ON alice.fin_taxes FOR DELETE USING (TRUE);
