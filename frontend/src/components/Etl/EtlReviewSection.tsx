"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { WikiSourcePanel } from "@/components/Wiki/WikiSourcePanel";
import i18n, { intlLocale } from "@/i18n/config";
import { formatDate } from "@/i18n/format";
import { ReviewFlag, ReviewItem, ReviewValues, etlApi } from "@/services/etlApi";
import { AbsTime, useEtl, useEtlAction } from "./EtlCommon";

type TFn = (key: string, opts?: Record<string, unknown>) => string;

/** Amount with currency in the active locale; null → "--". */
export function formatAmount(v: unknown, currency?: unknown): string {
  if (v === null || v === undefined || v === "") return "--";
  const n = Number(v);
  if (Number.isNaN(n)) return String(v);
  const loc = intlLocale(i18n.language);
  const cur = typeof currency === "string" && /^[A-Za-z]{3}$/.test(currency) ? currency.toUpperCase() : null;
  try {
    return cur
      ? new Intl.NumberFormat(loc, { style: "currency", currency: cur }).format(n)
      : new Intl.NumberFormat(loc, { minimumFractionDigits: 2, maximumFractionDigits: 6 }).format(n);
  } catch {
    return String(v);
  }
}

function formatPlain(v: unknown): string {
  const n = Number(v);
  return Number.isNaN(n) ? String(v) : new Intl.NumberFormat(intlLocale(i18n.language), { maximumFractionDigits: 6 }).format(n);
}

/** Fields shown per flag in the detail: [value key, kind]; kind money = with the currency of the values. */
const FIELDS: Record<ReviewFlag, [string, "money" | "number" | "text" | "list" | "percent"][]> = {
  balance_mismatch: [
    ["opening_balance", "money"],
    ["booked_sum", "money"],
    ["expected_closing", "money"],
    ["closing_balance", "money"],
    ["difference", "money"],
  ],
  line_items_mismatch: [
    ["items_sum", "money"],
    ["net", "money"],
    ["gross", "money"],
    ["difference", "money"],
  ],
  amount_mismatch: [
    ["action", "text"],
    ["quantity", "number"],
    ["price", "money"],
    ["exchange_rate", "number"],
    ["gross", "money"],
    ["fees", "money"],
    ["taxes", "money"],
    ["final_amount", "money"],
    ["difference", "money"],
  ],
  settlement_without_transaction: [["missing", "list"]],
  cancellation_unmatched: [
    ["order_number", "text"],
    ["cancelled_order_number", "text"],
    ["depot_number", "text"],
    ["isin", "text"],
  ],
  classification_uncertain: [
    ["type", "text"],
    ["confidence", "percent"],
  ],
  summary_language_uncertain: [["summary", "text"]],
};

function currencyOf(flag: ReviewFlag, v: ReviewValues): unknown {
  if (flag === "amount_mismatch") return v.gross_currency ?? v.currency;
  return v.currency;
}

/** One value of the detail; missing → "not recognised" (AK-10). */
function renderValue(t: TFn, flag: ReviewFlag, key: string, kind: string, v: ReviewValues): string {
  const val = v[key];
  if (val === null || val === undefined || val === "" || (Array.isArray(val) && val.length === 0 && kind !== "list")) {
    return key === "difference" && flag === "amount_mismatch" ? t("etl.review.differenceUnknown") : t("etl.review.notRecognised");
  }
  if (kind === "list") return (val as string[]).map((m) => t(`etl.review.missing.${m}`, { defaultValue: m })).join(", ");
  if (kind === "money") {
    const cur = key === "price" ? v.price_currency : key === "exchange_rate" ? v.exchange_rate_currency : currencyOf(flag, v);
    return formatAmount(val, cur);
  }
  if (kind === "percent") return `${formatPlain(val)} %`;
  if (kind === "number") {
    return key === "exchange_rate" && v.exchange_rate_currency
      ? `${formatPlain(val)} ${v.exchange_rate_currency}`
      : formatPlain(val);
  }
  if (flag === "classification_uncertain" && key === "type") return t(`etl.review.types.${String(val)}`, { defaultValue: String(val) });
  return String(val);
}

/** Short statement in the list: difference with currency, missing details, type with certainty (AK-3). */
export function reviewShort(t: TFn, it: ReviewItem): string {
  const v = it.values;
  switch (it.flag) {
    case "balance_mismatch":
    case "line_items_mismatch":
    case "amount_mismatch":
      return v.difference === null || v.difference === undefined
        ? t("etl.review.differenceUnknown")
        : t("etl.review.short.difference", { value: formatAmount(v.difference, v.currency) });
    case "settlement_without_transaction":
      return (Array.isArray(v.missing) ? v.missing : [])
        .map((m) => t(`etl.review.missing.${m}`, { defaultValue: m }))
        .join(", ");
    case "cancellation_unmatched":
      return v.cancelled_order_number ? t("etl.review.short.cancelled", { value: v.cancelled_order_number }) : t("etl.review.notRecognised");
    case "classification_uncertain":
      return t("etl.review.short.classification", {
        type: t(`etl.review.types.${String(v.type)}`, { defaultValue: String(v.type ?? "--") }),
        confidence: v.confidence === null || v.confidence === undefined ? "--" : formatPlain(v.confidence),
      });
    case "summary_language_uncertain":
      return String(v.summary ?? "").slice(0, 100);
  }
}

export function ReviewDate({ value }: { value: string | null }) {
  return <>{value ? formatDate(value) : "--"}</>;
}

/** Stable reference: WikiSourcePanel reloads its content whenever `onForbidden` changes. */
const goHome = () => {
  window.location.href = "/";
};

/** Section "Prüfbedarf" in the source detail (AK-10–14, AK-15, AK-18); absent without flags (AK-13). */
export function EtlReviewSection({ sourceId, items }: { sourceId: string; items: ReviewItem[] }) {
  const { t } = useTranslation();
  const { registerDown } = useEtl();
  const act = useEtlAction();
  const [panel, setPanel] = useState<string | null>(null);
  if (items.length === 0) return null;
  return (
    <section className="space-y-2" data-testid="etl-review-section">
      <h4 className="font-medium">{t("etl.review.title")}</h4>
      <ul className="space-y-2">
        {items.map((it) => (
          <li key={it.flag} className="space-y-2 rounded-md border p-2" data-flag={it.flag}>
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{t(`etl.review.flags.${it.flag}`)}</span>
              <Badge variant={it.checked ? "secondary" : "outline"}>
                {it.checked ? t("etl.review.statusChecked") : t("etl.review.statusOpen")}
              </Badge>
              <Button
                size="sm"
                variant={it.checked ? "outline" : "default"}
                className="ml-auto h-8"
                disabled={registerDown}
                onClick={() =>
                  act(
                    () =>
                      it.checked
                        ? etlApi.reviewUncheck(sourceId, it.flag)
                        : etlApi.reviewCheck(sourceId, it.flag, it.compare_value),
                    () => (it.checked ? t("etl.review.uncheckedToast") : t("etl.review.checkedToast"))
                  )
                }
              >
                {it.checked ? t("etl.review.uncheck") : t("etl.review.check")}
              </Button>
            </div>
            {it.checked && (
              <p className="text-xs text-muted-foreground">
                {t("etl.review.checkedBy", { name: it.checked_by })} · <AbsTime value={it.checked_at} />
              </p>
            )}
            <dl className="space-y-1">
              {FIELDS[it.flag].map(([key, kind]) => (
                <div key={key} className="grid grid-cols-[130px_1fr] gap-2 text-sm">
                  <dt className="text-muted-foreground">{t(`etl.review.fields.${key}`)}</dt>
                  <dd className="min-w-0 whitespace-pre-wrap break-words [overflow-wrap:anywhere]">
                    {renderValue(t, it.flag, key, kind, it.values)}
                  </dd>
                </div>
              ))}
            </dl>
          </li>
        ))}
      </ul>
      <Button size="sm" variant="outline" className="h-8" onClick={() => setPanel(sourceId)}>
        {t("etl.review.viewContent")}
      </Button>
      <Sheet open={panel !== null} onOpenChange={(o) => !o && setPanel(null)}>
        <SheetContent side="right" className="flex w-full flex-col p-0 sm:max-w-2xl" data-testid="etl-review-panel">
          <SheetHeader className="sr-only">
            <SheetTitle>{t("etl.review.viewContent")}</SheetTitle>
            <SheetDescription>{panel}</SheetDescription>
          </SheetHeader>
          {panel && (
            <WikiSourcePanel
              sourceId={panel}
              onOpen={setPanel}
              onClose={() => setPanel(null)}
              onForbidden={goHome}
            />
          )}
        </SheetContent>
      </Sheet>
    </section>
  );
}
