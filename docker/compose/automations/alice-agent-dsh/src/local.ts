// Local tool without any service: exact arithmetic (the model must not calculate itself).
export const DESCRIPTION =
  "Berechnet lokal den Gesamtwert eines Depots: Summe aus Stückzahl × Kurs je Position. " +
  "Nur mit Kursen aus der Cloud-Recherche aufrufen; Positionen ohne Kurs weglassen und das sagen.";
export const SCHEMA = {
  type: "object",
  properties: {
    positions: {
      type: "array",
      items: {
        type: "object",
        properties: { isin: { type: "string" }, quantity: { type: "number" }, price: { type: "number" } },
        required: ["isin", "quantity", "price"],
      },
    },
  },
  required: ["positions"],
};

export function calculateValue(args: any): unknown {
  const positions = args?.positions;
  if (!Array.isArray(positions) || positions.some((p) =>
    typeof p?.quantity !== "number" || typeof p?.price !== "number" || typeof p?.isin !== "string")) {
    return { error: "invalid_parameter", message: "positions: Liste mit isin, quantity, price erwartet." };
  }
  // cents as integers: no floating point drift in the sum
  const cents = positions.map((p) => Math.round(p.quantity * p.price * 100));
  return {
    positions: positions.map((p, i) => ({ isin: p.isin, value: cents[i] / 100 })),
    total: cents.reduce((a, b) => a + b, 0) / 100,
  };
}
