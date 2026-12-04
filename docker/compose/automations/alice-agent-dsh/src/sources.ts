// Sources of an answer: every archive hit (source_id) and wiki page that a tool delivered.
const SOURCE_ID = /^[a-z0-9]{12}$/;
type Found = Map<string, { id: string; title: string }>;

export function collect(value: unknown, found: Found = new Map()): Found {
  if (Array.isArray(value)) {
    for (const v of value) collect(v, found);
  } else if (value && typeof value === "object") {
    const o = value as Record<string, unknown>;
    if (typeof o.source_id === "string" && SOURCE_ID.test(o.source_id) && !found.has(o.source_id)) {
      found.set(o.source_id, { id: o.source_id, title: String(o.title ?? "") });
    }
    if (o.kind === "wiki_page" && typeof o.id === "string" && !found.has(o.id)) {
      found.set(o.id, { id: o.id, title: String(o.title ?? "") });
    }
    for (const v of Object.values(o)) collect(v, found);
  }
  return found;
}

export function fromToolCalls(calls: Array<{ result: unknown }>) {
  const found: Found = new Map();
  for (const c of calls) collect(c.result, found);
  return [...found.values()];
}
