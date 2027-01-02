-- PROJ-124 (extension): attachments follow their deleted mail (alice-mail-import). Idempotent.
BEGIN;
ALTER TABLE alice.mail_attachment_mails ADD COLUMN IF NOT EXISTS detached_at TIMESTAMPTZ;
COMMENT ON COLUMN alice.mail_attachment_mails.detached_at IS
    'Archive locations of the attachment sources removed because the mail is deleted (NULL: attached)';
COMMIT;
