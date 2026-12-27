"""Finance calculation (PROJ-174): FIFO, position values, sums and yearly values.

Pure functions on Decimal, no I/O. Rounding happens only in render.py.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

ZERO = Decimal(0)
ACQUISITIONS = ("buy", "reinvest")
FEE_ONLY_ACTIONS = ("dividend", "advance_lump_sum")  # their fees reduce the total result


@dataclass
class Tx:
    """An active transaction (counts in the values)."""
    id: int
    action: str
    trade_date: date
    quantity: Decimal
    gross: Decimal
    fees: Decimal
    taxes: Decimal
    captured: object = None


@dataclass
class Move:
    """Movements of one calendar year (by trade date)."""
    buys: Decimal = ZERO
    reinvestments: Decimal = ZERO
    sales: Decimal = ZERO
    realized_gain: Decimal = ZERO
    dividends: Decimal = ZERO
    fees: Decimal = ZERO
    taxes: Decimal = ZERO
    fees_div_adv: Decimal = ZERO

    @property
    def realized_before_tax(self) -> Decimal:
        return self.realized_gain + self.dividends - self.fees_div_adv


@dataclass
class Position:
    depot_id: int
    isin: str
    wkn: str | None = None
    name: str | None = None
    quantity: Decimal = ZERO
    cost_basis: Decimal = ZERO
    realized_gain: Decimal = ZERO
    dividends: Decimal = ZERO
    fees: Decimal = ZERO
    taxes: Decimal = ZERO
    fees_div_adv: Decimal = ZERO
    uncovered_quantity: Decimal = ZERO
    first_uncovered_year: int | None = None
    amount_mismatch_count: int = 0
    moves: dict[int, Move] = field(default_factory=dict)
    # year -> (quantity, cost basis) after the last transaction of that year
    year_state: dict[int, tuple[Decimal, Decimal]] = field(default_factory=dict)
    first_year: int | None = None

    @property
    def incomplete(self) -> bool:
        return self.uncovered_quantity > 0

    @property
    def closed(self) -> bool:
        return self.quantity == 0

    def state_at_end_of(self, year: int) -> tuple[Decimal, Decimal]:
        earlier = [y for y in self.year_state if y <= year]
        return self.year_state[max(earlier)] if earlier else (ZERO, ZERO)


def compute_position(pos: Position, txs: list[Tx]) -> Position:
    """FIFO over the active transactions of one depot + ISIN; fills `pos`."""
    ordered = sorted(txs, key=lambda t: (t.trade_date, 0 if t.action in ACQUISITIONS else 1,
                                         str(t.captured or ""), t.id))
    lots: deque[list[Decimal]] = deque()  # [quantity, cost]
    for t in ordered:
        year = t.trade_date.year
        mv = pos.moves.setdefault(year, Move())
        if pos.first_year is None:
            pos.first_year = year
        mv.fees += t.fees
        mv.taxes += t.taxes
        pos.fees += t.fees
        pos.taxes += t.taxes
        if t.action in ACQUISITIONS:
            cost = t.gross + t.fees
            lots.append([t.quantity, cost])
            if t.action == "buy":
                mv.buys += cost
            else:
                mv.reinvestments += cost
        elif t.action == "sell":
            need = t.quantity
            used_cost = ZERO
            while need > 0 and lots:
                lot = lots[0]
                if lot[0] <= need:
                    used_cost += lot[1]
                    need -= lot[0]
                    lots.popleft()
                else:
                    part = lot[1] * need / lot[0]
                    used_cost += part
                    lot[0] -= need
                    lot[1] -= part
                    need = ZERO
            covered = t.quantity - need
            ratio = covered / t.quantity if t.quantity > 0 else ZERO
            realized = (t.gross - t.fees) * ratio - used_cost
            mv.sales += t.gross - t.fees
            mv.realized_gain += realized
            pos.realized_gain += realized
            if need > 0:
                pos.uncovered_quantity += need
                if pos.first_uncovered_year is None:
                    pos.first_uncovered_year = year
        elif t.action == "dividend":
            mv.dividends += t.gross
            pos.dividends += t.gross
        if t.action in FEE_ONLY_ACTIONS:
            mv.fees_div_adv += t.fees
            pos.fees_div_adv += t.fees
        pos.year_state[year] = (sum((l[0] for l in lots), ZERO), sum((l[1] for l in lots), ZERO))
    pos.quantity = sum((l[0] for l in lots), ZERO)
    pos.cost_basis = sum((l[1] for l in lots), ZERO)
    return pos


@dataclass
class Price:
    price: Decimal
    currency: str = "EUR"
    quoted_at: str | None = None
    change_abs: Decimal | None = None
    change_pct: Decimal | None = None
    stale: bool = False


@dataclass
class Values:
    """Values of one position or a sum."""
    cost_basis: Decimal = ZERO
    current_value: Decimal | None = ZERO
    book_gain: Decimal | None = ZERO
    book_gain_pct: Decimal | None = None
    realized_gain: Decimal = ZERO
    dividends: Decimal = ZERO
    fees: Decimal = ZERO
    taxes: Decimal = ZERO
    total_result_before_tax: Decimal | None = ZERO
    total_result_after_tax: Decimal | None = ZERO
    amount_mismatch_count: int = 0


def pct(gain: Decimal, cost: Decimal) -> Decimal | None:
    return gain / cost * 100 if cost != 0 else None


def position_values(pos: Position, price: Price | None) -> tuple[Values, bool]:
    """Values of a position; the flag says whether it could be valued (closed ones always can)."""
    v = Values(cost_basis=pos.cost_basis, realized_gain=pos.realized_gain, dividends=pos.dividends,
               fees=pos.fees, taxes=pos.taxes, amount_mismatch_count=pos.amount_mismatch_count)
    if pos.quantity > 0 and price is None:
        v.current_value = v.book_gain = v.total_result_before_tax = v.total_result_after_tax = None
        return v, False
    value = pos.quantity * price.price if pos.quantity > 0 else ZERO
    v.current_value = value
    v.book_gain = value - pos.cost_basis
    v.book_gain_pct = pct(v.book_gain, pos.cost_basis)
    v.total_result_before_tax = v.book_gain + pos.realized_gain + pos.dividends - pos.fees_div_adv
    v.total_result_after_tax = v.total_result_before_tax - pos.taxes
    return v, True


@dataclass
class Summary:
    values: Values
    positions_count: int = 0
    unvalued_count: int = 0
    stale_count: int = 0
    incomplete_count: int = 0


def summarize(positions: list[Position], prices: dict[str, Price]) -> Summary:
    """Sum over positions; current value / book gain only over valued positions."""
    s = Values(current_value=ZERO, book_gain=ZERO)
    out = Summary(values=s, positions_count=len(positions))
    valued_cost = ZERO
    for pos in positions:
        price = prices.get(pos.isin) if pos.quantity > 0 else None
        v, ok = position_values(pos, price)
        s.cost_basis += v.cost_basis
        s.realized_gain += v.realized_gain
        s.dividends += v.dividends
        s.fees += v.fees
        s.taxes += v.taxes
        s.amount_mismatch_count += v.amount_mismatch_count
        if pos.incomplete:
            out.incomplete_count += 1
        if price is not None and price.stale:
            out.stale_count += 1
        if ok:
            s.current_value += v.current_value
            s.book_gain += v.book_gain
            valued_cost += v.cost_basis
        else:
            out.unvalued_count += 1
    s.book_gain_pct = pct(s.book_gain, valued_cost)
    if out.unvalued_count:
        s.total_result_before_tax = s.total_result_after_tax = None
    else:
        s.total_result_before_tax = s.book_gain + s.realized_gain + s.dividends - sum(
            (p.fees_div_adv for p in positions), ZERO)
        s.total_result_after_tax = s.total_result_before_tax - s.taxes
    return out


# ---------------------------------------------------------------------------
# Yearly values
# ---------------------------------------------------------------------------

def year_range(positions: list[Position], current_year: int) -> list[int]:
    firsts = [p.first_year for p in positions if p.first_year is not None]
    return list(range(min(firsts), current_year + 1)) if firsts else []


def close_needs(positions: list[Position], years: list[int], current_year: int) -> dict[str, set[date]]:
    """Closing prices needed: ISIN -> year-end dates with a holding (past years only)."""
    need: dict[str, set[date]] = {}
    for pos in positions:
        for y in years:
            if y < current_year and pos.state_at_end_of(y)[0] > 0:
                need.setdefault(pos.isin, set()).add(date(y, 12, 31))
    return need


@dataclass
class YearRow:
    year: int
    provisional: bool
    move: Move
    portfolio_value: Decimal
    cost_basis: Decimal
    book_gain: Decimal
    unvalued_count: int
    incomplete_count: int
    total_result_before_tax: Decimal | None = None
    total_result_after_tax: Decimal | None = None


def yearly(positions: list[Position], years: list[int], current_year: int,
           current: dict[str, Price], closes: dict[tuple[str, date], Decimal]) -> list[YearRow]:
    rows: list[YearRow] = []
    prev_book_gain: Decimal | None = ZERO
    for y in years:
        move = Move()
        value = cost = gain = ZERO
        unvalued = incomplete = 0
        for pos in positions:
            m = pos.moves.get(y)
            if m:
                for f in ("buys", "reinvestments", "sales", "realized_gain", "dividends", "fees", "taxes",
                          "fees_div_adv"):
                    setattr(move, f, getattr(move, f) + getattr(m, f))
            qty, c = pos.state_at_end_of(y)
            cost += c
            if qty > 0:
                if y == current_year:
                    p = current.get(pos.isin)
                    price = p.price if p else None
                else:
                    price = closes.get((pos.isin, date(y, 12, 31)))
                if price is None:
                    unvalued += 1
                else:
                    value += qty * price
                    gain += qty * price - c
            if pos.first_uncovered_year is not None and pos.first_uncovered_year <= y:
                incomplete += 1
        row = YearRow(year=y, provisional=y == current_year, move=move, portfolio_value=value, cost_basis=cost,
                      book_gain=gain, unvalued_count=unvalued, incomplete_count=incomplete)
        if unvalued == 0 and prev_book_gain is not None:
            row.total_result_before_tax = move.realized_before_tax + gain - prev_book_gain
            row.total_result_after_tax = row.total_result_before_tax - move.taxes
        prev_book_gain = gain if unvalued == 0 else None
        rows.append(row)
    return rows
