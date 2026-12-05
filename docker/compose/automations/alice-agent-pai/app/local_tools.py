"""Local Python tool without any service: exact arithmetic (the model must not calculate itself)."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

SCHEMA = {"type": "object", "properties": {"positions": {"type": "array", "items": {
    "type": "object", "properties": {"isin": {"type": "string"}, "quantity": {"type": "number"}, "price": {"type": "number"}},
    "required": ["isin", "quantity", "price"]}}}, "required": ["positions"]}
DESCRIPTION = ("Berechnet lokal den Gesamtwert eines Depots: Summe aus Stückzahl × Kurs je Position. "
               "Nur mit Kursen aus der Cloud-Recherche aufrufen; Positionen ohne Kurs weglassen und das sagen.")


def calculate_value(positions: list) -> dict:
    total, rows = Decimal(0), []
    try:
        for p in positions:
            value = Decimal(str(p["quantity"])) * Decimal(str(p["price"]))
            total += value
            rows.append({"isin": p["isin"], "value": float(round(value, 2))})
    except (InvalidOperation, KeyError, TypeError):
        return {"error": "invalid_parameter", "message": "positions: Liste mit isin, quantity, price erwartet."}
    return {"positions": rows, "total": float(round(total, 2))}
