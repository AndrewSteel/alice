import i18n, { intlLocale } from "@/i18n/config";
import type { Dec } from "@/services/financeApi";

// PROJ-175: number formats for the finance page. Values arrive as decimal strings and are handed to
// Intl as strings (no float rounding); a missing value is "–", never 0.

export const DASH = "–";

type NumLike = Parameters<Intl.NumberFormat["format"]>[0];

function nf(opts: Intl.NumberFormatOptions): Intl.NumberFormat {
  return new Intl.NumberFormat(intlLocale(i18n.language), opts);
}
const fmt = (f: Intl.NumberFormat, v: string) => f.format(v as unknown as NumLike);
const ok = (v: Dec | undefined): v is string => v !== null && v !== undefined && v !== "";

export function money(v: Dec | undefined, signed = false): string {
  if (!ok(v)) return DASH;
  return fmt(nf({ style: "currency", currency: "EUR", minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: signed ? "exceptZero" : "auto" }), v);
}

export function percent(v: Dec | undefined, signed = true): string {
  if (!ok(v)) return DASH;
  return `${fmt(nf({ minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: signed ? "exceptZero" : "auto" }), v)} %`;
}

/** Prices: 2 to 4 decimals. */
export function price(v: Dec | undefined, currency?: string | null): string {
  if (!ok(v)) return DASH;
  const n = fmt(nf({ minimumFractionDigits: 2, maximumFractionDigits: 4 }), v);
  return currency && currency !== "EUR" ? `${n} ${currency}` : currency === "EUR" ? `${n} €` : n;
}

/** Quantities: unrounded, no superfluous zeros. */
export function quantity(v: Dec | undefined): string {
  if (!ok(v)) return DASH;
  return fmt(nf({ minimumFractionDigits: 0, maximumFractionDigits: 12 }), v);
}

export function amountWithCurrency(v: Dec | undefined, currency?: string | null): string {
  if (!ok(v)) return DASH;
  if (!currency || currency === "EUR") return money(v);
  return `${fmt(nf({ minimumFractionDigits: 2, maximumFractionDigits: 4 }), v)} ${currency}`;
}

export function toneClass(v: Dec | undefined): string {
  if (!ok(v)) return "";
  const n = Number(v);
  if (n > 0) return "text-emerald-600 dark:text-emerald-400";
  if (n < 0) return "text-red-600 dark:text-red-400";
  return "";
}

/** Numeric value for sorting; null stays null (sorted last). */
export function num(v: Dec | undefined): number | null {
  if (!ok(v)) return null;
  const n = Number(v);
  return Number.isNaN(n) ? null : n;
}

function toCents(v: string): bigint {
  const m = /^(-?)(\d+)(?:\.(\d+))?$/.exec(v.trim());
  if (!m) return BigInt(0);
  const cents = BigInt(m[2]) * BigInt(100) + BigInt(((m[3] ?? "") + "00").slice(0, 2));
  return m[1] ? -cents : cents;
}

/** AK-16: buys + reinvestments to the cent, with integers instead of floats. null if both are missing. */
export function sumExact(a: Dec | undefined, b: Dec | undefined): string | null {
  if (!ok(a) && !ok(b)) return null;
  const c = (ok(a) ? toCents(a) : BigInt(0)) + (ok(b) ? toCents(b) : BigInt(0));
  const neg = c < BigInt(0);
  const abs = neg ? -c : c;
  const s = abs.toString().padStart(3, "0");
  return `${neg ? "-" : ""}${s.slice(0, -2)}.${s.slice(-2)}`;
}
