-- PROJ-119 extension: new PROJ-118 fields in the document tables. Idempotent.
BEGIN;

-- 18.5 New fields from PROJ-118 (extension 2026-12-02). Existing rows stay valid (NULL, flag false)
-- until the re-classification fills them; idempotent.
ALTER TABLE alice.doc_documents ADD COLUMN IF NOT EXISTS document_period TEXT;        -- 'YYYY' or 'YYYY-MM', only if document_date is empty
ALTER TABLE alice.doc_documents ADD COLUMN IF NOT EXISTS sender_original TEXT;
ALTER TABLE alice.doc_documents ADD COLUMN IF NOT EXISTS recipient_original TEXT;
ALTER TABLE alice.doc_invoices ADD COLUMN IF NOT EXISTS line_items_mismatch BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE alice.doc_invoices ADD COLUMN IF NOT EXISTS line_items_difference NUMERIC;
ALTER TABLE alice.doc_contracts ADD COLUMN IF NOT EXISTS contract_partner_original TEXT;
ALTER TABLE alice.doc_bank_transactions ADD COLUMN IF NOT EXISTS booking_type TEXT;
CREATE INDEX IF NOT EXISTS idx_doc_bank_transactions_type ON alice.doc_bank_transactions(booking_type);

COMMIT;
