import type { TFunction } from "i18next";
import { DmsApiError } from "@/services/dms";

/** Known API error codes; each has a text under settings.dms.errors.<code>. */
const KNOWN_CODES = new Set([
  "network",
  "unauthorized",
  "forbidden",
  "path_required",
  "path_too_long",
  "path_is_mount",
  "outside_mount",
  "path_exists",
  "invalid_id",
  "invalid_body",
  "no_fields",
  "folder_not_found",
  "path_not_found",
  "path_not_readable",
  "nas_unreachable",
  "database_unavailable",
]);

/** Translated message for an error from the DMS service; unknown codes get the generic text. */
export function dmsErrorMessage(t: TFunction, err: unknown): string {
  const code = err instanceof DmsApiError ? err.code : "generic";
  return t(`settings.dms.errors.${KNOWN_CODES.has(code) ? code : "generic"}`);
}
