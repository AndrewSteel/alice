"""Local Python tool without any service: exact arithmetic (the model must not calculate itself)."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

SCHEMA = {"type": "object", "properties": {"positions": {"type": "array", "items": {
    "type": "object", "properties": {"isin": {"type": "string"}, "quantity": {"type": "number"},
                                     "price": {"type": ["number", "null"], "description": "null/weglassen: kein Kurs ermittelbar"}},
    "required": ["isin", "quantity"]}}}, "required": ["positions"]}
DESCRIPTION = ("Berechnet lokal den Wert je Position (Stückzahl × Kurs) und die Summe eines Depots. Alle Positionen "
               "übergeben; bei Positionen ohne Kurs den Kurs weglassen (sie werden ohne Wert genannt, nichts wird "
               "geschätzt). Den Kurs nie selbst erfinden.")


def calculate_value(positions: list) -> dict:
    total, rows, without = Decimal(0), [], []
    try:
        for p in positions:
            if p.get("price") is None:
                without.append({"isin": p["isin"], "quantity": p["quantity"]})
                continue
            value = Decimal(str(p["quantity"])) * Decimal(str(p["price"]))
            total += value
            rows.append({"isin": p["isin"], "quantity": p["quantity"], "price": p["price"],
                         "value": float(round(value, 2))})
    except (InvalidOperation, KeyError, TypeError, AttributeError):
        return {"error": "invalid_parameter", "message": "positions: Liste mit isin, quantity und optional price erwartet."}
    return {"positions": rows, "without_price": without, "total": float(round(total, 2)),
            "total_covers": "nur die Positionen mit Kurs" if without else "alle Positionen"}
