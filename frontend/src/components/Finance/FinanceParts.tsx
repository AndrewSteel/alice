"use client";

import { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle } from "lucide-react";
import { cn } from "@/lib/utils";
import { money, percent, toneClass } from "@/lib/financeFormat";
import type { Counts, Dec, Values } from "@/services/financeApi";

/** A warning sign with its text always visible (no hover needed, AK-24). */
export function Warn({ children, onClick, testId }: { children: ReactNode; onClick?: () => void; testId?: string }) {
  const body = (
    <>
      <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
      <span>{children}</span>
    </>
  );
  const cls = "flex items-start gap-1 text-left text-xs text-amber-700 dark:text-amber-400";
  return onClick ? (
    <button type="button" onClick={onClick} data-testid={testId} className={cn(cls, "hover:underline")}>
      {body}
    </button>
  ) : (
    <div data-testid={testId} className={cls}>
      {body}
    </div>
  );
}

/** Gain/loss: colour and sign (AK-32). */
export function Gain({ value, pct }: { value: Dec | undefined; pct?: Dec }) {
  return (
    <span className={cn("whitespace-nowrap", toneClass(value))}>
      {money(value, true)}
      {pct !== undefined && <span className="ml-1 text-xs">({percent(pct)})</span>}
    </span>
  );
}

export function Result({ value }: { value: Dec | undefined }) {
  return <span className={cn("whitespace-nowrap", toneClass(value))}>{money(value, true)}</span>;
}

/** Notices for sums (total, depot, year) from the counters of the API. */
export function CountNotices({ c, mismatch }: { c: Partial<Counts> & { amount_mismatch_count?: number }; mismatch?: boolean }) {
  const { t } = useTranslation();
  return (
    <>
      {!!c.incomplete_count && <Warn testId="notice-incomplete">{t("finance.notice.incompleteCount", { count: c.incomplete_count })}</Warn>}
      {!!c.unvalued_count && <Warn testId="notice-unvalued">{t("finance.notice.unvaluedCount", { count: c.unvalued_count })}</Warn>}
      {!!c.stale_count && <Warn testId="notice-stale">{t("finance.notice.staleCount", { count: c.stale_count })}</Warn>}
      {mismatch !== false && !!c.amount_mismatch_count && (
        <Warn testId="notice-mismatch">{t("finance.notice.mismatchCount", { count: c.amount_mismatch_count })}</Warn>
      )}
    </>
  );
}

function Item({ label, children, wide }: { label: string; children: ReactNode; wide?: boolean }) {
  return (
    <div className={cn("min-w-0", wide && "col-span-2 sm:col-span-1")}>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="break-words text-sm font-medium">{children}</dd>
    </div>
  );
}

/** "All values" head, same on every level. */
export function ValuesHead({ v }: { v: Values }) {
  const { t } = useTranslation();
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3 lg:grid-cols-5" data-testid="values-head">
      <Item label={t("finance.values.currentValue")}>{money(v.current_value)}</Item>
      <Item label={t("finance.values.costBasis")}>{money(v.cost_basis)}</Item>
      <Item label={t("finance.values.bookGain")}>
        <Gain value={v.book_gain} pct={v.book_gain_pct} />
      </Item>
      <Item label={t("finance.values.realizedGain")}>
        <Result value={v.realized_gain} />
      </Item>
      <Item label={t("finance.values.dividends")}>{money(v.dividends)}</Item>
      <Item label={t("finance.values.fees")}>{money(v.fees)}</Item>
      <Item label={t("finance.values.taxes")}>{money(v.taxes)}</Item>
      <Item label={t("finance.values.totalBefore")}>
        <Result value={v.total_result_before_tax} />
      </Item>
      <Item label={t("finance.values.totalAfter")}>
        <Result value={v.total_result_after_tax} />
      </Item>
    </dl>
  );
}
