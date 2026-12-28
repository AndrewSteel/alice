"use client";

import { ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";
import { ChevronDown, ChevronRight, Info } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { useIsMobile } from "@/hooks/use-mobile";
import { money, sumExact } from "@/lib/financeFormat";
import { cn } from "@/lib/utils";
import type { YearRow, YearsView } from "@/services/financeApi";
import { Gain, Result, Warn } from "./FinanceParts";

const GRID = "grid grid-cols-[1.5rem_5rem_repeat(6,minmax(0,1fr))] items-center gap-2";

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  );
}

function YearNotices({ y }: { y: YearRow }) {
  const { t } = useTranslation();
  return (
    <>
      {y.incomplete &&
        (y.incomplete_count ? (
          <Warn testId="notice-incomplete">{t("finance.notice.incompleteCount", { count: y.incomplete_count })}</Warn>
        ) : (
          <Warn testId="notice-incomplete">{t("finance.notice.incompleteYear")}</Warn>
        ))}
      {!!y.unvalued_count && <Warn testId="notice-unvalued">{t("finance.notice.unvaluedCount", { count: y.unvalued_count })}</Warn>}
    </>
  );
}

function YearRowView({ y, mobile }: { y: YearRow; mobile: boolean }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const buys = sumExact(y.buys, y.reinvestments);
  const label = (
    <span className="font-medium">
      {y.year}
      {y.provisional && (
        <Badge variant="outline" className="ml-2 text-[10px]">
          {t("finance.years.provisional")}
        </Badge>
      )}
    </span>
  );
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="rounded-md border border-border" data-testid={`year-${y.year}`}>
      <CollapsibleTrigger className="w-full px-3 py-2 text-left" aria-label={t("finance.years.toggle", { year: y.year })}>
        {mobile ? (
          <div className="flex items-center gap-2">
            {open ? <ChevronDown className="h-4 w-4 shrink-0" aria-hidden /> : <ChevronRight className="h-4 w-4 shrink-0" aria-hidden />}
            <div className="min-w-0 flex-1">{label}</div>
            <div className="text-right text-sm">
              <div>{money(y.portfolio_value)}</div>
              <Result value={y.total_result_after_tax} />
            </div>
          </div>
        ) : (
          <div className={GRID}>
            {open ? <ChevronDown className="h-4 w-4" aria-hidden /> : <ChevronRight className="h-4 w-4" aria-hidden />}
            {label}
            <span className="text-right text-sm">{money(buys)}</span>
            <span className="text-right text-sm">{money(y.sales)}</span>
            <span className="text-right text-sm">{money(y.dividends)}</span>
            <span className="text-right text-sm"><Result value={y.realized_result_after_tax} /></span>
            <span className="text-right text-sm">{money(y.portfolio_value)}</span>
            <span className="text-right text-sm"><Result value={y.total_result_after_tax} /></span>
          </div>
        )}
      </CollapsibleTrigger>
      <div className="space-y-1 px-3 pb-2">
        <YearNotices y={y} />
      </div>
      <CollapsibleContent>
        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 border-t border-border px-3 py-2 sm:grid-cols-3 lg:grid-cols-4">
          {mobile && <Detail label={t("finance.years.buysTotal")}>{money(buys)}</Detail>}
          {mobile && <Detail label={t("finance.years.sales")}>{money(y.sales)}</Detail>}
          {mobile && <Detail label={t("finance.values.dividends")}>{money(y.dividends)}</Detail>}
          {mobile && <Detail label={t("finance.years.realizedAfter")}><Result value={y.realized_result_after_tax} /></Detail>}
          <Detail label={t("finance.years.buys")}>{money(y.buys)}</Detail>
          <Detail label={t("finance.years.reinvestments")}>{money(y.reinvestments)}</Detail>
          <Detail label={t("finance.values.realizedGain")}><Result value={y.realized_gain} /></Detail>
          <Detail label={t("finance.values.fees")}>{money(y.fees)}</Detail>
          <Detail label={t("finance.values.taxes")}>{money(y.taxes)}</Detail>
          <Detail label={t("finance.years.costBasisEnd")}>{money(y.cost_basis)}</Detail>
          <Detail label={t("finance.years.bookGainEnd")}><Gain value={y.book_gain} /></Detail>
          <Detail label={t("finance.years.realizedBefore")}><Result value={y.realized_result_before_tax} /></Detail>
          <Detail label={t("finance.values.totalBefore")}><Result value={y.total_result_before_tax} /></Detail>
        </dl>
      </CollapsibleContent>
    </Collapsible>
  );
}

/** "Years" tab, same on all three levels (AK-15 to AK-18). */
export function FinanceYears({ view }: { view: YearsView }) {
  const { t } = useTranslation();
  const isMobile = useIsMobile() === true;
  if (view.years.length === 0) {
    return <p className="py-6 text-center text-sm text-muted-foreground" data-testid="years-empty">{t("finance.years.empty")}</p>;
  }
  const total = view.total;
  return (
    <section className="space-y-2" data-testid="years-view">
      <div className="flex items-center gap-1">
        <h2 className="text-sm font-semibold">{t("finance.years.title")}</h2>
        <Popover>
          <PopoverTrigger aria-label={t("finance.years.infoLabel")} className="rounded p-1 text-muted-foreground hover:text-foreground" data-testid="years-info">
            <Info className="h-4 w-4" aria-hidden />
          </PopoverTrigger>
          <PopoverContent className="text-sm" data-testid="years-info-text">
            {t("finance.years.info")}
          </PopoverContent>
        </Popover>
      </div>
      {!isMobile && (
        <div className={cn(GRID, "px-3 text-xs text-muted-foreground")} aria-hidden>
          <span />
          <span>{t("finance.years.year")}</span>
          <span className="text-right">{t("finance.years.buysTotal")}</span>
          <span className="text-right">{t("finance.years.sales")}</span>
          <span className="text-right">{t("finance.values.dividends")}</span>
          <span className="text-right">{t("finance.years.realizedAfter")}</span>
          <span className="text-right">{t("finance.years.valueEnd")}</span>
          <span className="text-right">{t("finance.values.totalAfter")}</span>
        </div>
      )}
      {view.years.map((y) => (
        <YearRowView key={y.year} y={y} mobile={isMobile} />
      ))}
      {total && (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 rounded-md bg-muted/50 px-3 py-2 sm:grid-cols-3 lg:grid-cols-6" data-testid="years-total">
          <Detail label={t("finance.values.realizedGain")}><Result value={total.realized_gain} /></Detail>
          <Detail label={t("finance.values.dividends")}>{money(total.dividends)}</Detail>
          <Detail label={t("finance.values.fees")}>{money(total.fees)}</Detail>
          <Detail label={t("finance.values.taxes")}>{money(total.taxes)}</Detail>
          <Detail label={t("finance.values.totalBefore")}><Result value={total.total_result_before_tax} /></Detail>
          <Detail label={t("finance.values.totalAfter")}><Result value={total.total_result_after_tax} /></Detail>
        </dl>
      )}
    </section>
  );
}
