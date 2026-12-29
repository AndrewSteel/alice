-- PROJ-176: review checks of the admin for content flags in the ETL status view. Idempotent.
-- A check is valid while compare_value equals the current comparison value of the flag (see
-- alice-etl-status queries.py); another value makes the case open again. Nothing else reads or writes it.
CREATE TABLE IF NOT EXISTS alice.etl_review_checks (
    source_id      VARCHAR(12)  NOT NULL,
    flag           VARCHAR(40)  NOT NULL,
    compare_value  TEXT         NOT NULL DEFAULT '',
    checked_by     TEXT         NOT NULL,
    checked_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    PRIMARY KEY (source_id, flag)
);
ALTER TABLE alice.etl_review_checks ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS etl_review_checks_all ON alice.etl_review_checks;
CREATE POLICY etl_review_checks_all ON alice.etl_review_checks FOR ALL USING (TRUE) WITH CHECK (TRUE);

-- partial indexes: the flag counts stay fast with tens of thousands of documents
CREATE INDEX IF NOT EXISTS idx_doc_documents_cls_uncertain ON alice.doc_documents(id) WHERE classification_uncertain;
CREATE INDEX IF NOT EXISTS idx_doc_documents_lang_uncertain ON alice.doc_documents(id) WHERE summary_language_uncertain;
CREATE INDEX IF NOT EXISTS idx_doc_bank_statements_mismatch ON alice.doc_bank_statements(document_id) WHERE balance_mismatch;
CREATE INDEX IF NOT EXISTS idx_doc_invoices_mismatch ON alice.doc_invoices(document_id) WHERE line_items_mismatch;
CREATE INDEX IF NOT EXISTS idx_doc_security_settlements_mismatch ON alice.doc_security_settlements(document_id) WHERE amount_mismatch;
CREATE INDEX IF NOT EXISTS idx_fin_transactions_unmatched ON alice.fin_transactions(document_id) WHERE cancellation_unmatched;
