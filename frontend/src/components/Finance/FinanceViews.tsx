"use client";

import { MouseEvent, ReactNode, useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { ArrowDown, ArrowUp, ChevronDown, ChevronRight, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useIsMobile } from "@/hooks/use-mobile";
import { formatDate, formatDateTimeShort } from "@/i18n/format";
import { DASH, amountWithCurrency, money, num, percent, price, quantity, toneClass } from "@/lib/financeFormat";
import { cn } from "@/lib/utils";
import type { Depot, DepotsView, InstrumentView as InstrumentData, Position, PositionsView, Transaction } from "@/services/financeApi";
import { CountNotices, Gain, Result, ValuesHead, Warn } from "./FinanceParts";

export type Nav = (href: string) => void;

export function depotLabel(d: Depot): string {
  return [d.bank, d.depot_number].filter(Boolean).join(" ") || String(d.id);
}

export function FLink({ href, nav, className, children, testId }: { href: string; nav: Nav; className?: string; children: ReactNode; testId?: string }) {
  const click = (e: MouseEvent) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    nav(href);
  };
  return (
    <a href={href} onClick={click} className={cn("hover:underline", className)} data-testid={testId}>
      {children}
    </a>
  );
}

const depotHref = (id: number | string) => `/finance/${encodeURIComponent(String(id))}`;
const posHref = (depot: string, isin: string) => `${depotHref(depot)}/${encodeURIComponent(isin)}`;

/* ---------------- Level 1 ---------------- */

export function OverviewView({ view, nav }: { view: DepotsView; nav: Nav }) {
  const { t } = useTranslation();
  if (view.depots.length === 0) {
    return (
      <div className="py-8 text-center" data-testid="finance-empty">
        <h2 className="text-lg font-semibold">{t("finance.empty.title")}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("finance.empty.hint")}</p>
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <section className="space-y-2 rounded-lg border border-border p-4" data-testid="total-head">
        <h2 className="text-sm font-semibold">{t("finance.total")}</h2>
        <ValuesHead v={view.total} />
        <div className="space-y-1">
          <CountNotices c={view.total} />
        </div>
      </section>
      <div className="grid gap-3 md:grid-cols-2" data-testid="depot-cards">
        {view.depots.map((d) => (
          <FLink key={d.id} href={depotHref(d.id)} nav={nav} className="block rounded-lg border border-border p-4 hover:bg-accent/40 hover:no-underline" testId={`depot-card-${d.id}`}>
            <div className="font-semibold">{d.bank ?? DASH}</div>
            <div className="text-xs text-muted-foreground">
              {t("finance.depotNumber")} {d.depot_number ?? DASH} · {d.account_holder ?? DASH}
            </div>
            <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
              <div><dt className="text-xs text-muted-foreground">{t("finance.values.currentValue")}</dt><dd className="font-medium">{money(d.current_value)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">{t("finance.values.costBasis")}</dt><dd>{money(d.cost_basis)}</dd></div>
              <div><dt className="text-xs text-muted-foreground">{t("finance.values.bookGain")}</dt><dd><Gain value={d.book_gain} pct={d.book_gain_pct} /></dd></div>
              <div><dt className="text-xs text-muted-foreground">{t("finance.values.totalAfter")}</dt><dd><Result value={d.total_result_after_tax} /></dd></div>
            </dl>
            <div className="mt-2 space-y-1">
              <CountNotices c={d} />
            </div>
          </FLink>
        ))}
      </div>
    </div>
  );
}

/* ---------------- Level 2 ---------------- */

function PositionNotices({ p, onMismatch }: { p: Position; onMismatch?: () => void }) {
  const { t } = useTranslation();
  return (
    <>
      {p.incomplete && <Warn testId="notice-incomplete">{t("finance.notice.incomplete", { qty: quantity(p.uncovered_quantity) })}</Warn>}
      {!p.valued && <Warn testId="notice-unvalued">{t("finance.notice.noPrice")}</Warn>}
      {p.valued && p.price_stale && (
        <Warn testId="notice-stale">{t("finance.notice.stale", { at: p.price_at ? formatDateTimeShort(p.price_at) : DASH })}</Warn>
      )}
      {p.amount_mismatch_count > 0 && (
        <Warn testId="notice-mismatch" onClick={onMismatch}>
          {t("finance.notice.mismatch", { count: p.amount_mismatch_count })}
        </Warn>
      )}
    </>
  );
}

export function PriceLine({ p }: { p: Position }) {
  return (
    <span className="whitespace-nowrap">
      {price(p.price, p.price_currency)}
      {p.price_change_pct != null && (
        <span className={cn("ml-1 text-xs", toneClass(p.price_change_pct))}>({percent(p.price_change_pct)})</span>
      )}
    </span>
  );
}

type SortKey = "name" | "quantity" | "price" | "cost_basis" | "current_value" | "book_gain" | "total_result_after_tax";
const COLUMNS: SortKey[] = ["name", "quantity", "price", "cost_basis", "current_value", "book_gain", "total_result_after_tax"];

function sortPositions(list: Position[], key: SortKey, dir: "asc" | "desc"): Position[] {
  const sign = dir === "asc" ? 1 : -1;
  return [...list].sort((a, b) => {
    if (key === "name") {
      const an = a.name ?? "", bn = b.name ?? "";
      if (!an && !bn) return 0;
      if (!an) return 1;
      if (!bn) return -1;
      return sign * an.localeCompare(bn);
    }
    const x = num(a[key]), y = num(b[key]);
    if (x === null && y === null) return 0;
    if (x === null) return 1; // empty values always last
    if (y === null) return -1;
    return sign * (x - y);
  });
}

function SoldPositions({ list, depot, nav, forceOpen }: { list: Position[]; depot: string; nav: Nav; forceOpen: boolean }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(forceOpen);
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="rounded-md border border-border" data-testid="sold-positions">
      <CollapsibleTrigger className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm font-medium">
        {open ? <ChevronDown className="h-4 w-4" aria-hidden /> : <ChevronRight className="h-4 w-4" aria-hidden />}
        {t("finance.sold.title", { count: list.length })}
      </CollapsibleTrigger>
      {/* Visible while collapsed, so the notices of the depot head can be traced to this section. */}
      <div className="space-y-1 px-3 pb-2 empty:hidden" data-testid="sold-notices">
        <CountNotices
          c={{
            incomplete_count: list.filter((p) => p.incomplete).length,
            amount_mismatch_count: list.reduce((n, p) => n + p.amount_mismatch_count, 0),
          }}
        />
      </div>
      <CollapsibleContent>
        <p className="px-3 pb-2 text-xs text-muted-foreground">{t("finance.sold.included")}</p>
        <ul className="divide-y divide-border">
          {list.map((p) => (
            <li key={p.isin} className="grid grid-cols-2 gap-x-3 gap-y-1 px-3 py-2 text-sm sm:grid-cols-4">
              <FLink href={posHref(depot, p.isin)} nav={nav} className="col-span-2 break-words font-medium sm:col-span-1" testId={`sold-${p.isin}`}>
                {p.name ?? p.isin}
              </FLink>
              <div><span className="block text-xs text-muted-foreground">{t("finance.values.realizedGain")}</span><Result value={p.realized_gain} /></div>
              <div><span className="block text-xs text-muted-foreground">{t("finance.values.dividends")}</span>{money(p.dividends)}</div>
              <div><span className="block text-xs text-muted-foreground">{t("finance.values.totalAfter")}</span><Result value={p.total_result_after_tax} /></div>
              <div className="col-span-2 space-y-1 sm:col-span-4"><PositionNotices p={p} /></div>
            </li>
          ))}
        </ul>
      </CollapsibleContent>
    </Collapsible>
  );
}

export function DepotView({ view, depotId, nav }: { view: PositionsView; depotId: string; nav: Nav }) {
  const { t } = useTranslation();
  const isMobile = useIsMobile() === true;
  const [sort, setSort] = useState<{ key: SortKey; dir: "asc" | "desc" }>({ key: "current_value", dir: "desc" });
  const open = useMemo(() => sortPositions(view.positions.filter((p) => !p.closed), sort.key, sort.dir), [view, sort]);
  const sold = useMemo(() => view.positions.filter((p) => p.closed), [view]);
  const d = view.depot;
  const toggle = (key: SortKey) =>
    setSort((s) => (s.key === key ? { key, dir: s.dir === "asc" ? "desc" : "asc" } : { key, dir: "asc" }));

  return (
    <div className="space-y-4">
      <section className="space-y-2 rounded-lg border border-border p-4" data-testid="depot-head">
        <h2 className="font-semibold">{depotLabel(d)}</h2>
        <p className="text-xs text-muted-foreground">{d.account_holder ?? DASH}</p>
        <ValuesHead v={d} />
        <div className="space-y-1">
          <CountNotices c={d} />
        </div>
      </section>

      {open.length === 0 ? (
        <p className="text-sm text-muted-foreground" data-testid="no-holdings">{t("finance.noHoldings")}</p>
      ) : isMobile ? (
        <div className="space-y-2" data-testid="positions-cards">
          {open.map((p) => (
            <div key={p.isin} className="rounded-lg border border-border p-3" data-testid={`position-${p.isin}`}>
              <FLink href={posHref(depotId, p.isin)} nav={nav} className="block break-words font-medium">{p.name ?? p.isin}</FLink>
              <dl className="mt-2 grid grid-cols-3 gap-2 text-sm">
                <div><dt className="text-xs text-muted-foreground">{t("finance.values.currentValue")}</dt><dd>{money(p.current_value)}</dd></div>
                <div><dt className="text-xs text-muted-foreground">{t("finance.values.bookGain")}</dt><dd><Gain value={p.book_gain} /></dd></div>
                <div><dt className="text-xs text-muted-foreground">{t("finance.values.totalAfter")}</dt><dd><Result value={p.total_result_after_tax} /></dd></div>
              </dl>
              <div className="mt-2 space-y-1"><PositionNotices p={p} /></div>
            </div>
          ))}
        </div>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-border" data-testid="positions-table">
          <Table>
            <TableHeader>
              <TableRow>
                {COLUMNS.map((c) => (
                  <TableHead key={c} className={c === "name" ? "" : "text-right"} aria-sort={sort.key === c ? (sort.dir === "asc" ? "ascending" : "descending") : "none"}>
                    <button type="button" onClick={() => toggle(c)} className="inline-flex items-center gap-1 font-medium" data-testid={`sort-${c}`}>
                      {t(`finance.columns.${c}`)}
                      {sort.key === c && (sort.dir === "asc" ? <ArrowUp className="h-3 w-3" aria-hidden /> : <ArrowDown className="h-3 w-3" aria-hidden />)}
                    </button>
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {open.map((p) => (
                <TableRow key={p.isin} data-testid={`position-${p.isin}`}>
                  <TableCell className="max-w-[18rem] align-top">
                    <FLink href={posHref(depotId, p.isin)} nav={nav} className="block truncate font-medium" testId={`open-${p.isin}`}>
                      <span title={p.name ?? p.isin}>{p.name ?? p.isin}</span>
                    </FLink>
                    <div className="text-xs text-muted-foreground">{p.isin} · {p.wkn ?? DASH}</div>
                    <div className="mt-1 space-y-1"><PositionNotices p={p} /></div>
                  </TableCell>
                  <TableCell className="text-right align-top">{quantity(p.quantity)}</TableCell>
                  <TableCell className="text-right align-top"><PriceLine p={p} /></TableCell>
                  <TableCell className="text-right align-top">{money(p.cost_basis)}</TableCell>
                  <TableCell className="text-right align-top">{money(p.current_value)}</TableCell>
                  <TableCell className="text-right align-top"><Gain value={p.book_gain} pct={p.book_gain_pct} /></TableCell>
                  <TableCell className="text-right align-top"><Result value={p.total_result_after_tax} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      {sold.length > 0 && <SoldPositions list={sold} depot={depotId} nav={nav} forceOpen={open.length === 0} />}
    </div>
  );
}

/* ---------------- Level 3 ---------------- */

const ACTIONS = ["buy", "sell", "reinvest", "dividend", "advance_lump_sum", "cancellation"];

function TxRow({ tx, highlighted, onJump, onReceipt, receiptActive }: {
  tx: Transaction;
  highlighted: boolean;
  onJump: (id: number | string) => void;
  onReceipt: (docId: string) => void;
  receiptActive: boolean;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const action = ACTIONS.includes(tx.action) ? t(`finance.action.${tx.action}`) : tx.action;
  const ref =
    tx.duplicate_of != null ? { id: tx.duplicate_of, text: t("finance.tx.reason.duplicate") }
    : tx.cancelled_by != null ? { id: tx.cancelled_by, text: t("finance.tx.reason.cancelled") }
    : tx.cancels != null ? { id: tx.cancels, text: t("finance.tx.reason.cancellation") }
    : null;
  const reason = !tx.counted
    ? ref?.text ?? (tx.cancellation_unmatched ? t("finance.tx.reason.unmatched") : tx.duplicate ? t("finance.tx.reason.duplicate") : tx.cancelled ? t("finance.tx.reason.cancelled") : tx.action === "cancellation" ? t("finance.tx.reason.cancellation") : t("finance.tx.reason.other"))
    : null;
  const fields: [string, string | null][] = [
    [t("finance.tx.quantity"), tx.quantity != null ? quantity(tx.quantity) : null],
    [t("finance.tx.price"), tx.price != null ? price(tx.price, tx.price_currency) : null],
    [t("finance.tx.gross"), tx.gross_amount != null ? amountWithCurrency(tx.gross_amount, tx.gross_currency) : null],
    [t("finance.tx.fees"), tx.fees_total != null ? money(tx.fees_total) : null],
    [t("finance.tx.taxes"), tx.taxes_total != null ? money(tx.taxes_total) : null],
  ];
  const isMobile = useIsMobile() === true;
  const details: [string, string | null][] = [
    [t("finance.tx.valueDate"), tx.value_date ? formatDate(tx.value_date) : null],
    [t("finance.tx.exchange"), tx.exchange],
    [t("finance.tx.orderNumber"), tx.order_number],
    [t("finance.tx.exchangeRate"), tx.exchange_rate != null ? `${price(tx.exchange_rate)}${tx.exchange_rate_currency ? ` ${tx.exchange_rate_currency}` : ""}` : null],
    [t("finance.tx.dividendPerUnit"), tx.dividend_per_unit != null ? amountWithCurrency(tx.dividend_per_unit, tx.dividend_currency) : null],
  ];
  return (
    <Collapsible
      open={open}
      onOpenChange={setOpen}
      id={`tx-${tx.id}`}
      data-testid={`tx-${tx.id}`}
      data-counted={tx.counted ? "true" : "false"}
      className={cn("rounded-md border border-border", !tx.counted && "bg-muted/40 text-muted-foreground", highlighted && "ring-2 ring-amber-500")}
    >
      <CollapsibleTrigger className="grid w-full grid-cols-[1rem_5.5rem_1fr_auto] items-center gap-2 px-3 py-2 text-left text-sm sm:grid-cols-[1rem_5.5rem_6rem_repeat(5,minmax(0,1fr))]">
        {open ? <ChevronDown className="h-4 w-4" aria-hidden /> : <ChevronRight className="h-4 w-4" aria-hidden />}
        <span>{tx.trade_date ? formatDate(tx.trade_date) : DASH}</span>
        <span className="font-medium">{action}</span>
        {fields.map(([label, v], i) => (
          <span key={label} className={cn("hidden text-right sm:block", i === 2 && "")} title={label}>{v ?? DASH}</span>
        ))}
        <span className="text-right sm:hidden">{fields[2][1] ?? DASH}</span>
      </CollapsibleTrigger>
      <div className="space-y-1 px-3 pb-2">
        {reason && (
          <div className="flex flex-wrap items-center gap-2 text-xs" data-testid="tx-reason">
            <span>{t("finance.tx.notCounted")}: {reason}</span>
            {ref && (
              <Button type="button" variant="link" size="sm" className="h-auto p-0 text-xs" onClick={() => onJump(ref.id)} data-testid="tx-counterpart">
                {t("finance.tx.showCounterpart")}
              </Button>
            )}
          </div>
        )}
        {tx.amount_mismatch && (
          <Warn testId="tx-mismatch">{t("finance.tx.mismatch", { diff: money(tx.amount_difference, true) })}</Warn>
        )}
      </div>
      <CollapsibleContent>
        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 border-t border-border px-3 py-2 text-sm sm:grid-cols-3 lg:grid-cols-4">
          {isMobile && fields.filter(([, v]) => v !== null).map(([l, v]) => (
            <div key={l}><dt className="text-xs text-muted-foreground">{l}</dt><dd>{v}</dd></div>
          ))}
          {details.filter(([, v]) => v).map(([l, v]) => (
            <div key={l}><dt className="text-xs text-muted-foreground">{l}</dt><dd className="break-words">{v}</dd></div>
          ))}
          {tx.fees.length > 0 && (
            <div className="col-span-2">
              <dt className="text-xs text-muted-foreground">{t("finance.tx.feesDetail")}</dt>
              <dd>{tx.fees.map((f, i) => <div key={i}>{f.type}: {amountWithCurrency(f.amount, f.currency)}</div>)}</dd>
            </div>
          )}
          {tx.taxes.length > 0 && (
            <div className="col-span-2">
              <dt className="text-xs text-muted-foreground">{t("finance.tx.taxesDetail")}</dt>
              <dd>{tx.taxes.map((x, i) => <div key={i}>{x.type}{x.rate != null ? ` (${percent(x.rate, false)})` : ""}: {amountWithCurrency(x.amount, x.currency)}</div>)}</dd>
            </div>
          )}
        </dl>
        {tx.document_id && (
          <div className="px-3 pb-2">
            <Button type="button" size="sm" variant={receiptActive ? "default" : "outline"} className="gap-1" onClick={() => onReceipt(tx.document_id!)} data-testid="tx-receipt">
              <FileText className="h-4 w-4" aria-hidden />
              {t("finance.tx.receipt")}
            </Button>
          </div>
        )}
      </CollapsibleContent>
    </Collapsible>
  );
}

export function InstrumentView({ view, onReceipt, activeSource }: { view: InstrumentData; onReceipt: (id: string) => void; activeSource: string | null }) {
  const { t } = useTranslation();
  const [showUncounted, setShowUncounted] = useState(false);
  const [highlight, setHighlight] = useState<number | string | null>(null);
  const p = view.position;
  const uncounted = view.transactions.filter((x) => !x.counted);
  const visible = showUncounted ? view.transactions : view.transactions.filter((x) => x.counted);

  useEffect(() => {
    if (highlight === null) return;
    const el = document.getElementById(`tx-${highlight}`);
    el?.scrollIntoView?.({ block: "center" });
  }, [highlight, showUncounted]);

  const jump = (id: number | string) => {
    const target = view.transactions.find((x) => String(x.id) === String(id));
    if (target && !target.counted) setShowUncounted(true);
    setHighlight(id);
  };
  const jumpMismatch = () => {
    // a mismatching transaction that does not count is hidden: show it (AK-23)
    const hidden = view.transactions.find((x) => x.amount_mismatch && !x.counted);
    const target = hidden ?? view.transactions.find((x) => x.amount_mismatch);
    if (!target) return;
    if (hidden) setShowUncounted(true);
    setHighlight(target.id);
  };

  return (
    <div className="space-y-4">
      <section className="space-y-2 rounded-lg border border-border p-4" data-testid="instrument-head">
        <h2 className="break-words text-lg font-semibold" data-testid="instrument-name">{p.name ?? p.isin}</h2>
        <p className="text-xs text-muted-foreground">
          {t("finance.isin")} {p.isin} · {t("finance.wkn")} {p.wkn ?? DASH} · {t("finance.columns.quantity")} {quantity(p.quantity)}
        </p>
        <p className="text-sm">
          {t("finance.columns.price")}: <PriceLine p={p} />
          {p.price_at && <span className="ml-2 text-xs text-muted-foreground">{t("finance.priceAt", { at: formatDateTimeShort(p.price_at) })}</span>}
        </p>
        <ValuesHead v={p} />
        <div className="space-y-1"><PositionNotices p={p} onMismatch={jumpMismatch} /></div>
      </section>

      <section className="space-y-2">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">{t("finance.tx.title")}</h2>
          {uncounted.length > 0 && (
            <label className="flex items-center gap-2 text-sm">
              <Switch checked={showUncounted} onCheckedChange={setShowUncounted} data-testid="toggle-uncounted" />
              {t("finance.tx.showUncounted", { count: uncounted.length })}
            </label>
          )}
        </div>
        {visible.length === 0 ? (
          <p className="text-sm text-muted-foreground" data-testid="tx-empty">
            {uncounted.length > 0 ? t("finance.tx.onlyUncounted") : t("finance.tx.none")}
          </p>
        ) : (
          <>
            <div className="hidden grid-cols-[1rem_5.5rem_6rem_repeat(5,minmax(0,1fr))] gap-2 px-3 text-xs text-muted-foreground sm:grid" aria-hidden>
              <span /><span>{t("finance.tx.date")}</span><span>{t("finance.tx.action")}</span>
              <span className="text-right">{t("finance.tx.quantity")}</span><span className="text-right">{t("finance.tx.price")}</span>
              <span className="text-right">{t("finance.tx.gross")}</span><span className="text-right">{t("finance.tx.fees")}</span><span className="text-right">{t("finance.tx.taxes")}</span>
            </div>
            <div className="space-y-2" data-testid="tx-list">
              {visible.map((tx) => (
                <TxRow key={tx.id} tx={tx} highlighted={String(highlight) === String(tx.id)} onJump={jump} onReceipt={onReceipt} receiptActive={activeSource === tx.document_id} />
              ))}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
