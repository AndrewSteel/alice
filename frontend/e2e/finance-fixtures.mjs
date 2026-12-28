// PROJ-175: invented test data for the finance page (no real depots, names or holdings).
const vals = (o = {}) => ({
  cost_basis: "1000.00", current_value: "1200.00", book_gain: "200.00", book_gain_pct: "20.00",
  realized_gain: "10.00", dividends: "5.00", fees: "3.00", taxes: "2.00",
  total_result_before_tax: "215.00", total_result_after_tax: "213.00", incomplete: false, amount_mismatch_count: 0, ...o,
});
const counts = (o = {}) => ({ positions_count: 3, unvalued_count: 0, stale_count: 0, incomplete_count: 0, ...o });
const nullVals = { current_value: null, book_gain: null, book_gain_pct: null, total_result_after_tax: null, total_result_before_tax: null };
const pos = (isin, name, o = {}) => ({
  isin, wkn: "A1B2C3", name, quantity: "10", closed: false, price: "120.0000", price_currency: "EUR", price_at: "2026-12-28T09:00:00Z",
  price_change_abs: "1.0000", price_change_pct: "0.84", price_stale: false, uncovered_quantity: "0", valued: true, ...vals(), ...o,
});

export const depots = {
  total: { ...vals({ current_value: "3000.50", total_result_after_tax: null, amount_mismatch_count: 1 }), ...counts({ unvalued_count: 1, incomplete_count: 1, stale_count: 1 }) },
  depots: [
    { id: 1, bank: "Testbank", depot_number: "000111", account_holder: "Erika Muster", ...vals({ current_value: "2000.00" }), ...counts() },
    { id: 2, bank: "Zweitbank", depot_number: "000222", account_holder: "Max Muster", ...vals({ current_value: "1000.50" }), ...counts() },
  ],
};
export const positions1 = {
  depot: depots.depots[0],
  positions: [
    pos("DE0000000001", "Alpha Fonds", { current_value: "300.00", price: "30.1234" }),
    pos("DE0000000002", "Beta Aktie", { current_value: "900.00", incomplete: true, uncovered_quantity: "60", amount_mismatch_count: 2 }),
    pos("DE0000000003", "Gamma ohne Kurs", { valued: false, price: null, price_at: null, price_change_abs: null, price_change_pct: null, ...nullVals }),
    pos("DE0000000004", "Delta veraltet", { current_value: "50.00", price_stale: true, price_at: "2026-12-20T08:00:00Z" }),
    ...Array.from({ length: 12 }, (_, i) =>
      pos(`DE00000001${String(i).padStart(2, "0")}`, `Verkauft ${i + 1}`, { closed: true, quantity: "0", current_value: "0.00", ...(i === 2 ? { incomplete: true, uncovered_quantity: "70" } : {}) })),
  ],
};
const tx = (id, action, o = {}) => ({
  id, action, trade_date: "2026-03-01", value_date: "2026-03-03", quantity: "10", price: "100.0000", price_currency: "EUR",
  gross_amount: "1000.00", gross_currency: "EUR", exchange_rate: null, exchange_rate_currency: null, dividend_per_unit: null, dividend_currency: null,
  exchange: "XETRA", order_number: "ORD-1", fees: [{ type: "commission", amount: "1.00", currency: "EUR" }], fees_total: "1.00",
  taxes: [{ type: "kest", rate: "26.375", amount: "-2.00", currency: "EUR" }], taxes_total: "-2.00", document_id: "doc-1",
  duplicate: false, duplicate_of: null, cancelled: false, cancelled_by: null, cancels: null, cancellation_unmatched: false,
  amount_mismatch: false, amount_difference: null, counted: true, ...o,
});
export const instrument = {
  position: positions1.positions[1],
  transactions: [
    tx(10, "sell", { trade_date: "2026-06-01", exchange: null, order_number: null, document_id: null, amount_mismatch: true, amount_difference: "-0.50" }),
    tx(11, "buy", { trade_date: "2026-05-01" }),
    tx(12, "buy", { trade_date: "2026-05-01", duplicate: true, duplicate_of: 11, counted: false, amount_mismatch: true, amount_difference: "1.25" }),
    tx(13, "buy", { trade_date: "2026-04-01", cancelled: true, cancelled_by: 14, counted: false }),
    tx(14, "cancellation", { trade_date: "2026-04-02", cancels: 13, counted: false }),
  ],
};
const year = (y, o = {}) => ({
  year: y, provisional: false, buys: "1000.10", reinvestments: "50.20", sales: "200.00", realized_gain: "10.00", dividends: "5.00",
  fees: "1.00", taxes: "2.00", realized_result_before_tax: "15.00", realized_result_after_tax: "13.00", portfolio_value: "1500.00",
  cost_basis: "1300.00", book_gain: "200.00", total_result_before_tax: "215.00", total_result_after_tax: "213.00", incomplete: false, ...o,
});
export const years = {
  years: [year(2026, { provisional: true, incomplete: true, incomplete_count: 1 }), year(2025), year(2024, { total_result_after_tax: null })],
  total: { realized_gain: "30.00", dividends: "15.00", fees: "3.00", taxes: "6.00", total_result_before_tax: null, total_result_after_tax: null },
};
export const emptyDepots = { depots: [], total: { ...vals(), ...counts({ positions_count: 0 }) } };
