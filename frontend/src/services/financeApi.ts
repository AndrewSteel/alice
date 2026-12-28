import { fetchWithAuth } from "./fetchWithAuth";

// PROJ-175: read-only client of the finance API (alice-finance-api behind nginx /api/finance/).
// Amounts, percentages, quantities and prices are decimal strings; missing values are null.

const BASE = "/api/finance";

export type Dec = string | null;

export interface Values {
  cost_basis: Dec;
  current_value: Dec;
  book_gain: Dec;
  book_gain_pct: Dec;
  realized_gain: Dec;
  dividends: Dec;
  fees: Dec;
  taxes: Dec;
  total_result_before_tax: Dec;
  total_result_after_tax: Dec;
  incomplete: boolean;
  amount_mismatch_count: number;
}

export interface Counts {
  positions_count: number;
  unvalued_count: number;
  stale_count: number;
  incomplete_count: number;
}

export type Total = Values & Counts;
export interface Depot extends Total {
  id: number | string;
  bank: string | null;
  depot_number: string | null;
  account_holder: string | null;
}

export interface Position extends Values {
  isin: string;
  wkn: string | null;
  name: string | null;
  quantity: Dec;
  closed: boolean;
  price: Dec;
  price_currency: string | null;
  price_at: string | null;
  price_change_abs: Dec;
  price_change_pct: Dec;
  price_stale: boolean;
  uncovered_quantity: Dec;
  valued: boolean;
}

export interface Fee {
  type: string;
  amount: Dec;
  currency: string | null;
}
export interface Tax extends Fee {
  rate: Dec;
}

export interface Transaction {
  id: number | string;
  action: string;
  trade_date: string | null;
  value_date: string | null;
  quantity: Dec;
  price: Dec;
  price_currency: string | null;
  gross_amount: Dec;
  gross_currency: string | null;
  exchange_rate: Dec;
  exchange_rate_currency: string | null;
  dividend_per_unit: Dec;
  dividend_currency: string | null;
  exchange: string | null;
  order_number: string | null;
  fees: Fee[];
  fees_total: Dec;
  taxes: Tax[];
  taxes_total: Dec;
  document_id: string | null;
  duplicate: boolean;
  duplicate_of: number | string | null;
  cancelled: boolean;
  cancelled_by: number | string | null;
  cancels: number | string | null;
  cancellation_unmatched: boolean;
  amount_mismatch: boolean;
  amount_difference: Dec;
  counted: boolean;
}

export interface YearRow {
  year: number;
  provisional: boolean;
  buys: Dec;
  reinvestments: Dec;
  sales: Dec;
  realized_gain: Dec;
  dividends: Dec;
  fees: Dec;
  taxes: Dec;
  realized_result_before_tax: Dec;
  realized_result_after_tax: Dec;
  portfolio_value: Dec;
  cost_basis: Dec;
  book_gain: Dec;
  total_result_before_tax: Dec;
  total_result_after_tax: Dec;
  incomplete: boolean;
  incomplete_count?: number;
  unvalued_count?: number;
}

export interface YearsView {
  years: YearRow[];
  total: Partial<Values> | null;
}

export interface DepotsView {
  depots: Depot[];
  total: Total;
}
export interface PositionsView {
  depot: Depot;
  positions: Position[];
}
export interface InstrumentView {
  position: Position;
  transactions: Transaction[];
}

export class FinanceError extends Error {
  status: number;
  code: string;
  constructor(status: number, code: string) {
    super(code);
    this.status = status;
    this.code = code;
  }
}

async function get<T>(path: string): Promise<T> {
  let res: Response;
  try {
    res = await fetchWithAuth(`${BASE}${path}`);
  } catch (e) {
    if (e instanceof Error && /Session|authentication/i.test(e.message)) throw e;
    throw new FinanceError(0, "network");
  }
  let body: Record<string, unknown> = {};
  try {
    body = await res.json();
  } catch {
    body = {};
  }
  if (!res.ok) throw new FinanceError(res.status, String(body.error ?? "error"));
  return body as unknown as T;
}

const seg = encodeURIComponent;
const dp = (depot: string) => `/depots/${seg(depot)}`;
const ip = (depot: string, isin: string) => `${dp(depot)}/instruments/${seg(isin)}`;

export const financeApi = {
  depots: () => get<DepotsView>("/depots"),
  positions: (depot: string) => get<PositionsView>(`${dp(depot)}/positions`),
  instrument: (depot: string, isin: string) => get<InstrumentView>(ip(depot, isin)),
  years: (depot?: string, isin?: string) =>
    get<YearsView>(depot ? (isin ? `${ip(depot, isin)}/years` : `${dp(depot)}/years`) : "/years"),
};
