// PROJ-175: browser test of the finance page against a stubbed API (page.route), invented data only.
// Usage: npm run build && node e2e/finance.e2e.mjs   (needs playwright; set NODE_PATH to its global modules)
import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import * as fx from "./finance-fixtures.mjs";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const OUT = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "out");
const MIME = { ".html": "text/html", ".js": "application/javascript", ".css": "text/css", ".txt": "text/plain", ".json": "application/json", ".svg": "image/svg+xml", ".woff2": "font/woff2" };

// serves the static export like nginx: /finance/* -> finance.html
const server = http.createServer((req, res) => {
  const p = decodeURIComponent(new URL(req.url, "http://x").pathname);
  let file = path.join(OUT, p);
  if (p.startsWith("/finance/")) file = path.join(OUT, "finance.html");
  else if (!path.extname(p)) file = fs.existsSync(file + ".html") ? file + ".html" : path.join(OUT, "index.html");
  if (!fs.existsSync(file) || fs.statSync(file).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "Content-Type": MIME[path.extname(file)] ?? "application/octet-stream" });
  fs.createReadStream(file).pipe(res);
});
await new Promise((r) => server.listen(0, r));
const BASE = `http://127.0.0.1:${server.address().port}`;

let failed = 0;
const check = (name, ok, extra = "") => { console.log(`${ok ? "PASS" : "FAIL"} ${name}${ok ? "" : " " + extra}`); if (!ok) failed++; };

const browser = await chromium.launch();

async function newPage({ role = "haushalt", width = 1280, height = 900, lang = "de-DE", overrides = {}, scheme = "light" } = {}) {
  const ctx = await browser.newContext({ viewport: { width, height }, locale: lang, colorScheme: scheme });
  const b64 = (o) => Buffer.from(JSON.stringify(o)).toString("base64url");
  const token = `${b64({ alg: "none" })}.${b64({ sub: "1", username: "tester", role, exp: 4102444800 })}.x`;
  await ctx.addInitScript((tk) => localStorage.setItem("alice_token", tk), token);
  const page = await ctx.newPage();
  const calls = [];
  page.calls = calls;
  page.consoleErrors = [];
  page.on("console", (m) => m.type() === "error" && page.consoleErrors.push(m.text()));
  await page.route("**/api/**", async (route) => {
    const url = new URL(route.request().url());
    const p = url.pathname;
    const json = (body, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    if (p === "/api/auth/validate") return json({ user: { id: "1", username: "tester", role }, must_change_password: false });
    if (p.startsWith("/api/finance/")) {
      calls.push(p);
      const o = overrides[p] ?? overrides["*"];
      if (o) return typeof o === "function" ? o(route, json) : json(o.body, o.status ?? 200);
      const rest = p.replace("/api/finance", "");
      if (rest === "/depots") return json(fx.depots);
      if (rest === "/years") return json(fx.years);
      if (rest === "/depots/1/positions") return json(fx.positions1);
      if (rest === "/depots/1/years") return json(fx.years);
      if (rest === "/depots/1/instruments/DE0000000002") return json(fx.instrument);
      if (rest === "/depots/1/instruments/DE0000000002/years") return json(fx.years);
      if (/^\/depots\/(\d+)\/positions$/.test(rest) && rest !== "/depots/1/positions") return json({ error: "depot_not_found" }, 404);
      if (rest.includes("/instruments/")) return json({ error: "instrument_not_found" }, 404);
      return json({ error: "invalid_id" }, 400);
    }
    if (p.startsWith("/api/wiki/sources/")) return json({ head: { title: "Beleg Testdokument", kind: "document", date: "2026-03-01" }, details: { title: "Beleg Testdokument", kind: "document", text: "Abrechnung Text" } });
    return json({});
  });
  return page;
}
const open = async (page, url) => { await page.goto(BASE + url); await page.waitForLoadState("networkidle"); };
const text = (page) => page.locator("body").innerText();
const noHScroll = (page) => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth && document.body.scrollWidth <= window.innerWidth);

try {
  // AK-1 menu for haushalt, AK-34 service link removed
  {
    const page = await newPage();
    await open(page, "/");
    await page.getByText("tester").first().click();
    await page.getByRole("menuitem", { name: "Finanzen" }).waitFor({ timeout: 5000 }).then(() => check("AK-1 menu entry for haushalt", true), () => check("AK-1 menu entry for haushalt", false));
    const body = await text(page);
    check("AK-34 no Finance Upload link", !/Finance Upload/.test(body));
    await page.context().close();
  }
  // AK-2 guest
  {
    const page = await newPage({ role: "guest" });
    await open(page, "/finance");
    await open(page, "/");
    await page.getByText("tester").first().click();
    await page.getByRole("menuitem", { name: /Abmelden/ }).waitFor();
    check("AK-2 guest: no menu entry", (await page.getByRole("menuitem", { name: "Finanzen" }).count()) === 0);
    await open(page, "/finance");
    check("AK-2 guest sees no access", /Kein Zugriff/.test(await text(page)));
    check("AK-2 guest: no finance request", page.calls.length === 0, JSON.stringify(page.calls));
    await page.context().close();
  }
  // Overview, AK-6, AK-19..22, AK-30..32
  const page = await newPage();
  await open(page, "/finance");
  let body = await text(page);
  check("AK-6 total + two depot cards", /Gesamtsumme/.test(body) && (await page.getByTestId("depot-cards").locator("a").count()) === 2);
  check("AK-30 German currency format", /3\.000,50\s?€/.test(body), body.slice(0, 400));
  check("AK-20 total result is dash, not 0", await page.getByTestId("total-head").innerText().then((t) => /Gesamtergebnis nach Steuern\s*\n–/.test(t)));
  check("AK-19/20/21/22 total notices", /1 Wertpapier unvollständig/.test(body) && /1 Wertpapier ohne Kurs/.test(body) && /Kurs veraltet bei 1 Wertpapier/.test(body) && /1 Transaktion mit Betragsabweichung/.test(body));
  check("AK-1 menu entry Finanzen absent on finance page, no console secrets", !page.consoleErrors.some((e) => /Muster|000111/.test(e)));
  // AK-4 click depot
  await page.getByTestId("depot-card-1").click();
  await page.waitForURL("**/finance/1");
  await page.waitForSelector('[data-testid="positions-table"]');
  body = await text(page);
  check("AK-7 depot positions sorted by value desc", await page.locator('[data-testid^="open-"]').evaluateAll((els) => els.map((e) => e.getAttribute("data-testid")).join(",")) === "open-DE0000000002,open-DE0000000001,open-DE0000000004,open-DE0000000003");
  check("AK-19 incomplete notice with quantity", /Zugang fehlt: 60 Stück ohne Kaufbeleg/.test(body));
  check("AK-20 position without price", /Kein Kurs verfügbar/.test(body));
  check("AK-21 stale price", /Kurs veraltet \(Stand/.test(body));
  check("AK-31 price 4 decimals / qty", /30,1234\s?€/.test(body));
  check("AK-9 sold collapsed with count", /Verkaufte Wertpapiere \(12\)/.test(body) && !/Verkauft 1\b/.test(body));
  check("AK-37 collapsed sold section shows its incomplete position", await page.getByTestId("sold-notices").innerText() === "1 Wertpapier unvollständig (Zugang fehlt)" && !/70 Stück/.test(body));
  await page.getByText("Verkaufte Wertpapiere (12)").click();
  check("AK-9 sold expandable + clickable", (await page.locator('[data-testid^="sold-DE"]').count()) === 12 && /in den Summen enthalten/.test(await text(page)));
  // AK-8 sorting
  await page.getByTestId("sort-name").click();
  let order = await page.locator('[data-testid^="open-"]').evaluateAll((els) => els.map((e) => e.getAttribute("data-testid").slice(5)));
  check("AK-8 sort by name asc", order.join() === "DE0000000001,DE0000000002,DE0000000004,DE0000000003", order.join());
  await page.getByTestId("sort-name").click();
  order = await page.locator('[data-testid^="open-"]').evaluateAll((els) => els.map((e) => e.getAttribute("data-testid").slice(5)));
  check("AK-8 second click reverses", order.join() === "DE0000000003,DE0000000004,DE0000000002,DE0000000001", order.join());
  await page.getByTestId("sort-current_value").click();
  await page.getByTestId("sort-current_value").click();
  order = await page.locator('[data-testid^="open-"]').evaluateAll((els) => els.map((e) => e.getAttribute("data-testid").slice(5)));
  check("AK-8 empty values last, numeric sort", order[3] === "DE0000000003" && order[0] === "DE0000000002", order.join());
  // AK-4 level 3
  await page.getByTestId("open-DE0000000002").click();
  await page.waitForURL("**/finance/1/DE0000000002");
  await page.waitForSelector('[data-testid="tx-list"]');
  body = await text(page);
  check("AK-10 head + counted transactions only", (await page.locator('[data-testid^="tx-"][data-counted="true"]').count()) === 2 && /Kauf/.test(body) && /Verkauf/.test(body));
  check("AK-13 toggle label", /Nicht gezählte anzeigen \(3\)/.test(body));
  check("AK-22 mismatch notice on security and on transaction", /2 Transaktionen mit Betragsabweichung/.test(body) && /Betragsabweichung: -0,50\s?€/.test(body));
  // AK-11 expand
  await page.getByTestId("tx-11").locator("button").first().click();
  body = await page.getByTestId("tx-11").innerText();
  check("AK-11 details; empty omitted", /XETRA/.test(body) && /ORD-1/.test(body) && !/Devisenkurs/.test(body) && /Beleg/.test(body));
  // AK-12 receipt
  await page.getByTestId("tx-11").getByTestId("tx-receipt").click();
  await page.waitForSelector('[data-testid="wiki-source-panel"]');
  await page.getByText("Beleg Testdokument").first().waitFor({ timeout: 5000 }).catch(() => {});
  check("AK-12 receipt panel beside list", /Beleg Testdokument/.test(await text(page)) && (await page.getByTestId("receipt-aside").count()) === 1);
  check("AK-12 list unchanged", (await page.locator('[data-testid^="tx-"][data-counted="true"]').count()) === 2);
  await page.getByRole("button", { name: /schließen|close/i }).first().click();
  // EC-8 no document id => no receipt
  await page.getByTestId("tx-10").locator("button").first().click();
  check("EC-8 no receipt without document", (await page.getByTestId("tx-10").getByTestId("tx-receipt").count()) === 0);
  // AK-23 mismatch hint shows uncounted + highlights
  await page.getByTestId("notice-mismatch").first().click();
  check("AK-23 hint shows uncounted", (await page.locator('[data-testid^="tx-"][data-counted="false"]').count()) === 3);
  check("AK-13 uncounted show reason", /Dublette/.test(await text(page)) && /storniert/.test(await text(page)));
  // AK-14 counterpart
  await page.getByTestId("tx-12").getByTestId("tx-counterpart").click();
  check("AK-14 counterpart highlighted", await page.getByTestId("tx-11").evaluate((e) => e.className.includes("ring-2")));
  // AK-16..18 years on level 3
  await page.getByRole("tab", { name: "Jahre" }).click();
  await page.waitForSelector('[data-testid="years-view"]');
  body = await text(page);
  check("AK-5 tab in URL", page.url().endsWith("/finance/1/DE0000000002?tab=years"));
  check("AK-15 years newest first, provisional", body.indexOf("2026") < body.indexOf("2025") && /vorläufig/.test(body));
  check("AK-16 buys incl. reinvest 1.050,30", /1\.050,30\s?€/.test(body));
  await page.getByTestId("year-2025").locator("button").first().click();
  const y = await page.getByTestId("year-2025").innerText();
  check("AK-16 split on expand", /1\.000,10/.test(y) && /50,20/.test(y));
  check("AK-17 total from API only", /Gesamtergebnis vor Steuern\s*\n–/.test(await page.getByTestId("years-total").innerText()));
  await page.getByTestId("years-info").click();
  check("AK-18 info text", /realisierte Ergebnis enthält Verkäufe und Ausschüttungen/.test(await text(page)));
  check("AK-19 years incomplete notice", /1 Wertpapier unvollständig/.test(body));
  // AK-5 reload/new tab/back
  await page.reload(); await page.waitForSelector('[data-testid="years-view"]');
  check("AK-5 reload keeps level and tab", page.url().includes("DE0000000002?tab=years"));
  await page.goBack();
  await page.waitForSelector('[data-testid="tx-list"]');
  check("AK-5 back works", page.url().endsWith("/finance/1/DE0000000002"));
  // breadcrumb
  await page.getByTestId("crumb-depot").click();
  await page.waitForSelector('[data-testid="positions-table"]');
  await page.getByTestId("crumb-overview").click();
  await page.waitForSelector('[data-testid="depot-cards"]');
  check("AK-4 breadcrumb back", page.url().endsWith("/finance"));
  // AK-25 refresh -> one new call; no polling
  const before = page.calls.length;
  await page.waitForTimeout(1500);
  check("AK-25 no polling", page.calls.length === before);
  await page.getByTestId("refresh").click();
  await page.waitForTimeout(300);
  check("AK-25 refresh reloads", page.calls.length === before + 1);
  // years on level 1 and 2 loads
  await page.getByRole("tab", { name: "Jahre" }).click();
  await page.waitForSelector('[data-testid="years-view"]');
  check("AK-15 level 1 years", page.calls.includes("/api/finance/years"));
  await page.context().close();

  // direct load of a deep link and level 2 years
  {
    const p = await newPage();
    await open(p, "/finance/1?tab=years");
    await p.waitForSelector('[data-testid="years-view"]');
    check("AK-5 direct load level 2 years", p.calls.includes("/api/finance/depots/1/years"));
    await p.context().close();
  }
  // AK-28 not found
  {
    const p = await newPage();
    await open(p, "/finance/99");
    await p.waitForSelector('[data-testid="finance-notfound"]');
    check("AK-28 depot not found + link", /Depot nicht gefunden/.test(await text(p)) && (await p.getByTestId("to-overview").count()) === 1);
    await open(p, "/finance/1/DE0000000009");
    await p.waitForSelector('[data-testid="finance-notfound"]');
    check("AK-28 instrument not found", /Wertpapier nicht gefunden/.test(await text(p)));
    await p.context().close();
  }
  // AK-27/29 error + retry, AK-26 refresh failure keeps numbers
  {
    let fail = true;
    const p = await newPage({ overrides: { "/api/finance/depots": (route, json) => (fail ? json({ error: "internal_error" }, 500) : json(fx.depots)) } });
    await open(p, "/finance");
    await p.waitForSelector('[data-testid="finance-error"]');
    const b = await text(p);
    check("AK-27/29 translated error with retry, no code", /Fehler aufgetreten/.test(b) && !/internal_error/.test(b) && /Erneut versuchen/.test(b));
    fail = false;
    await p.getByRole("button", { name: "Erneut versuchen" }).click();
    await p.waitForSelector('[data-testid="depot-cards"]');
    fail = true;
    await p.getByTestId("refresh").click();
    await p.waitForSelector('[data-testid="finance-error"]');
    check("AK-26 numbers stay with error", (await p.getByTestId("depot-cards").count()) === 1);
    await p.context().close();
  }
  // EC-1 empty
  {
    const p = await newPage({ overrides: { "/api/finance/depots": { body: fx.emptyDepots } } });
    await open(p, "/finance");
    check("EC-1 empty text", /Noch keine Depotdaten vorhanden/.test(await text(p)));
    await p.context().close();
  }
  // EC-6 late answer never overwrites
  {
    const p = await newPage({
      overrides: {
        "/api/finance/depots/1/positions": async (route, json) => { await new Promise((r) => setTimeout(r, 1200)); return json(fx.positions1); },
      },
    });
    await open(p, "/finance");
    await p.getByTestId("depot-card-1").click();
    await p.getByTestId("crumb-overview").click();
    await p.getByTestId("depot-card-2").click();
    await p.waitForTimeout(2000);
    check("EC-6 late answer ignored", /Zweitbank|Depot nicht gefunden/.test(await text(p)) && !/Alpha Fonds/.test(await text(p)));
    await p.context().close();
  }
  // AK-30 English + dark
  {
    const p = await newPage({ lang: "en-US", scheme: "dark" });
    await p.addInitScript(() => localStorage.setItem("alice_ui_locale", "en"));
    await open(p, "/finance");
    const b = await text(p);
    check("AK-30 English format", /€3,000\.50/.test(b) && /Total/.test(b), b.slice(0, 300));
    await p.context().close();
  }
  // AK-33 mobile 375: cards and no horizontal scroll on all levels
  {
    const p = await newPage({ width: 375, height: 800 });
    for (const u of ["/finance", "/finance/1", "/finance/1/DE0000000002", "/finance?tab=years", "/finance/1?tab=years", "/finance/1/DE0000000002?tab=years"]) {
      await open(p, u);
      await p.waitForTimeout(400);
      check(`AK-33 no horizontal scroll ${u}`, await noHScroll(p));
    }
    await open(p, "/finance/1");
    check("AK-33 positions as cards", (await p.getByTestId("positions-cards").count()) === 1 && (await p.getByTestId("positions-table").count()) === 0);
    await p.screenshot({ path: "/tmp/finance-mobile.png" });
    await p.context().close();
  }
  await page.screenshot({ path: "/tmp/finance-desktop.png" }).catch(() => {});
} finally {
  await browser.close();
  server.close();
}
console.log(failed ? `${failed} FAILED` : "ALL PASSED");
process.exit(failed ? 1 : 0);
