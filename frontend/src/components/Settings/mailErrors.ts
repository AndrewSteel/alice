import type { TFunction } from "i18next";
import { MailApiError } from "@/services/mailApi";

/** Connection error codes shared by alice-mailbox-api and alice-mail-import (PROJ-140). */
const KNOWN = new Set([
  "login_rejected", "server_not_found", "server_unreachable", "connection_timeout", "tls_failed",
  "connection_lost", "password_unreadable", "imap_error",
  "display_name_required", "imap_host_required", "imap_username_required", "password_required",
  "invalid_port", "invalid_sync_interval", "invalid_start_date", "field_too_long", "invalid_id", "no_fields",
  "invalid_request", "mailbox_exists", "mailbox_not_found", "forbidden", "unauthorized",
  "database_unavailable", "encryption_unavailable", "network_error",
]);

/** Translated text for an API error code; unknown codes get the general message. */
export function mailErrorMessage(t: TFunction, err: unknown): string {
  const code = err instanceof MailApiError ? err.code : "network_error";
  return t(`settings.mail.errors.${KNOWN.has(code) ? code : "unknown_error"}`);
}

/** `last_error` of a mailbox: a code is translated, an old sentence from before PROJ-140 stays as it is. */
export function lastErrorMessage(t: TFunction, lastError: string): string {
  return KNOWN.has(lastError) ? t(`settings.mail.errors.${lastError}`) : lastError;
}
