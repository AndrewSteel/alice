"""Output format: money and percent with 2 decimals, quantities and prices unrounded; all as strings."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from .calc import Summary, Values, YearRow

CENT = Decimal("0.01")


def money(x: Decimal | None) -> str | None:
    if x is None:
        return None
    return format(Decimal(x).quantize(CENT, rounding=ROUND_HALF_UP), "f").replace("-0.00", "0.00")


def exact(x: Decimal | None) -> str | None:
    if x is None:
        return None
    d = Decimal(x)
    return format(d.quantize(Decimal(1)) if d == d.to_integral_value() else d.normalize(), "f")


def values(v: Values) -> dict:
    return {"cost_basis": money(v.cost_basis), "current_value": money(v.current_value),
            "book_gain": money(v.book_gain), "book_gain_pct": money(v.book_gain_pct),
            "realized_gain": money(v.realized_gain), "dividends": money(v.dividends), "fees": money(v.fees),
            "taxes": money(v.taxes), "total_result_before_tax": money(v.total_result_before_tax),
            "total_result_after_tax": money(v.total_result_after_tax),
            "amount_mismatch_count": v.amount_mismatch_count}


def summary(s: Summary) -> dict:
    return {**values(s.values), "incomplete": s.incomplete_count > 0, "incomplete_count": s.incomplete_count,
            "positions_count": s.positions_count, "unvalued_count": s.unvalued_count,
            "stale_count": s.stale_count}


def year_row(r: YearRow) -> dict:
    m = r.move
    return {"year": r.year, "provisional": r.provisional, "buys": money(m.buys),
            "reinvestments": money(m.reinvestments), "sales": money(m.sales),
            "realized_gain": money(m.realized_gain), "dividends": money(m.dividends), "fees": money(m.fees),
            "taxes": money(m.taxes), "realized_result_before_tax": money(m.realized_before_tax),
            "realized_result_after_tax": money(m.realized_before_tax - m.taxes),
            "portfolio_value": money(r.portfolio_value), "cost_basis": money(r.cost_basis),
            "book_gain": money(r.book_gain), "total_result_before_tax": money(r.total_result_before_tax),
            "total_result_after_tax": money(r.total_result_after_tax), "incomplete": r.incomplete_count > 0,
            "incomplete_count": r.incomplete_count, "unvalued_count": r.unvalued_count}


def year_total(rows: list[YearRow]) -> dict:
    def total(f):
        vals = [f(r) for r in rows]
        return None if any(v is None for v in vals) else sum(vals, Decimal(0))
    return {"realized_gain": money(sum((r.move.realized_gain for r in rows), Decimal(0))),
            "dividends": money(sum((r.move.dividends for r in rows), Decimal(0))),
            "fees": money(sum((r.move.fees for r in rows), Decimal(0))),
            "taxes": money(sum((r.move.taxes for r in rows), Decimal(0))),
            "total_result_before_tax": money(total(lambda r: r.total_result_before_tax)),
            "total_result_after_tax": money(total(lambda r: r.total_result_after_tax))}
