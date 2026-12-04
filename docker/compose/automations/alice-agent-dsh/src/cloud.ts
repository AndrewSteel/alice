// Cloud sub-agent (hybrid scenario, PROJ-136 pattern): `claude -p` gets ONLY the ISIN.
// The tool takes nothing but the ISIN and builds the prompt itself, so no quantity, amount, name or document
// content can reach the cloud, whatever the local model wants to pass. The complete prompt is logged.
import { execFile } from "node:child_process";
import type { Settings } from "./config.ts";
import type { Trace } from "./trace.ts";

const ISIN = /^[A-Z]{2}[A-Z0-9]{9}[0-9]$/;
const PRICE = /KURS=([0-9]+(?:[.,][0-9]+)?)\s+WAEHRUNG=([A-Z]{3})/;
const prompt = (isin: string) =>
  `Ermittle mit der Websuche den aktuellen Börsenkurs des Wertpapiers mit der ISIN ${isin}. ` +
  "Antworte ausschließlich im Format: KURS=<Zahl mit Punkt> WAEHRUNG=<ISO-Code>. " +
  "Wenn du keinen Kurs findest, antworte: KEIN KURS.";

export const DESCRIPTION =
  "Cloud-Recherche: ermittelt den aktuellen Kurs EINER ISIN im Internet. Nur die ISIN wird weitergegeben, " +
  "nie Mengen, Beträge oder Namen. Den Wert berechnest du danach lokal (calculate_value).";
export const SCHEMA = {
  type: "object",
  properties: { isin: { type: "string", description: "ISIN (12 Zeichen), z.B. aus query_securities" } },
  required: ["isin"], additionalProperties: false,
};

const unavailable = (isin: string) => ({
  error: "price_unavailable", isin,
  message: "Der aktuelle Kurs konnte nicht ermittelt werden. Nenne nur den Bestand, erfinde keinen Wert.",
});

export function researchPrice(rawIsin: unknown, s: Settings, trace: Trace): Promise<unknown> {
  const isin = String(rawIsin ?? "").trim().toUpperCase();
  if (!ISIN.test(isin)) {
    return Promise.resolve({ error: "invalid_parameter", message: "Die ISIN ist ungültig (12 Zeichen erwartet)." });
  }
  const p = prompt(isin);
  return new Promise((resolve) => {
    execFile(s.claudeBin, ["-p", p, "--allowedTools", "WebSearch"],
      { timeout: s.cloudTimeoutMs, encoding: "utf-8" }, (error, stdout) => {
        const m = PRICE.exec(stdout ?? "");
        if (error || !m) {
          trace.cloud(p, false, error ? error.name : String(stdout).slice(0, 200));
          return resolve(unavailable(isin));
        }
        const result = { isin, price: Number(m[1].replace(",", ".")), currency: m[2] };
        trace.cloud(p, true, { price: result.price, currency: result.currency });
        resolve(result);
      }).stdin?.end();
  });
}
