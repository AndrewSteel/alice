import assert from "node:assert/strict";
import { test } from "node:test";
import { calculateValue } from "../src/local.ts";
import { loadRegistry } from "../src/registry.ts";
import { researchPrice } from "../src/cloud.ts";
import { settingsFromEnv } from "../src/config.ts";
import { Trace } from "../src/trace.ts";
import { fromToolCalls } from "../src/sources.ts";

test("registry is declarative and complete", () => {
  const names = loadRegistry().map((t) => t.name);
  for (const n of ["search_documents", "search_emails", "get_source_details", "query_securities", "query_documents",
    "wiki_search", "wiki_read_page", "calendar_list_events"]) assert.ok(names.includes(n), n);
});

test("calculate_value is exact", () => {
  assert.equal((calculateValue({ positions: [{ isin: "A", quantity: 3, price: 0.1 }, { isin: "B", quantity: 1, price: 0.2 }] }) as any).total, 0.5);
  assert.equal((calculateValue({ positions: "x" }) as any).error, "invalid_parameter");
});

test("cloud tool rejects anything that is not an ISIN", async () => {
  const trace = new Trace();
  const res: any = await researchPrice("DE000TEST001; Menge 10 Betrag 1250", settingsFromEnv({}), trace);
  assert.equal(res.error, "invalid_parameter");
  assert.equal(trace.cloudCalls.length, 0);
});

test("sources: archive hits and wiki pages, deduplicated", () => {
  const found = fromToolCalls([
    { result: { results: [{ source_id: "doc000000001", title: "A" }, { source_id: "doc000000001", title: "A" }, { source_id: "bad" }] } },
    { result: { kind: "wiki_page", id: "wiki-x", title: "W" } }]);
  assert.deepEqual(found, [{ id: "doc000000001", title: "A" }, { id: "wiki-x", title: "W" }]);
});
