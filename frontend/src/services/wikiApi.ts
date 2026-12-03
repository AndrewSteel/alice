import { fetchWithAuth } from "./fetchWithAuth";

// PROJ-131: read-only interface to the LLM wiki (alice-wiki-view behind nginx /api/wiki/).

const BASE = "/api/wiki";

export const WIKI_TYPES = ["person", "organization", "contract", "account", "security", "place", "topic"] as const;
export type WikiType = (typeof WIKI_TYPES)[number];
export type WikiState =
  | "fact"
  | "synthesis"
  | "interpretation"
  | "hypothesis"
  | "open_question"
  | "contradiction"
  | "outdated";

export class WikiError extends Error {
  status: number;
  code: string;
  constructor(status: number, body: Record<string, unknown>) {
    super(String(body.detail ?? body.error ?? status));
    this.status = status;
    this.code = String(body.error ?? (status === 0 ? "network" : "error"));
  }
}

async function request<T>(path: string, params?: Record<string, string | number | undefined>): Promise<T> {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params ?? {})) {
    if (v !== undefined && v !== "") qs.set(k, String(v));
  }
  const url = `${BASE}${path}${qs.toString() ? `?${qs.toString()}` : ""}`;
  let res: Response;
  try {
    res = await fetchWithAuth(url);
  } catch (e) {
    if (e instanceof Error && /Session|authentication/i.test(e.message)) throw e;
    throw new WikiError(0, { error: "network" });
  }
  let body: Record<string, unknown> = {};
  try {
    body = await res.json();
  } catch {
    body = {};
  }
  if (!res.ok) throw new WikiError(res.status, body);
  return body as T;
}

export interface TreePage {
  id: string;
  title: string;
  broken: boolean;
}
export interface TreeFolder {
  type: WikiType;
  index_id: string;
  count: number;
  pages: TreePage[];
}
export interface LintInfo {
  exists: boolean;
  run_at: string | null;
  stale: boolean;
}
export interface WikiTree {
  folders: TreeFolder[];
  total: number;
  other: TreePage[];
  start: string;
  lint: LintInfo;
}

export type StatementItem = {
  kind: "statement";
  id: string | null;
  state: WikiState;
  date: string | null;
  by: string | null;
  text: string;
};
export type MarkdownItem = { kind: "md"; text: string };
export interface WikiSection {
  name: string | null;
  anchor: string;
  items: (StatementItem | MarkdownItem)[];
}
export interface LinkInfo {
  exists: boolean;
  target: string | null;
  title: string | null;
}
export interface SourceMeta {
  kind: string;
  title: string;
  deleted: boolean;
  date: string | null;
}
export interface WikiPageView {
  id?: string;
  type?: string;
  title: string | null;
  aliases?: string[];
  sections: WikiSection[];
  links: Record<string, LinkInfo>;
  sources: string[];
  source_meta: Record<string, SourceMeta>;
  source_meta_ok: boolean;
  source_count?: number;
  backlinks?: { type: WikiType; pages: { id: string; title: string }[] }[];
  broken?: string | null;
  raw?: string;
  merged_from?: string | null;
  synthesized?: boolean;
}
export interface WikiLintView extends WikiPageView, LintInfo {}

export interface SearchResult {
  id: string;
  type: string;
  title: string;
  match: "title" | "ident" | "alias" | "text" | "partial";
  missing?: string[];
  broken: boolean;
  snippet: { text: string; start: number | null; end: number | null };
}

export interface SourceDetails {
  source_id: string;
  kind: string;
  title?: string | null;
  summary?: string | null;
  text?: string;
  text_truncated?: boolean;
  next_offset?: number;
  mail?: Record<string, unknown>;
  attachments?: { filename?: string; type?: string; source_id?: string }[];
  parent_mails?: { source_id: string; title?: string }[];
  notes?: string[];
  metadata?: Record<string, unknown>;
}
export interface SourceView {
  head: { source_id: string; kind: string; title: string; deleted: boolean; date: string | null; path: string | null } | null;
  deleted: boolean;
  details: SourceDetails | null;
  related?: Record<string, SourceMeta>;
}

export const wikiApi = {
  tree: () => request<WikiTree>("/tree"),
  page: (id: string) => request<WikiPageView>(`/pages/${encodeURIComponent(id)}`),
  lint: () => request<WikiLintView>("/lint"),
  search: (q: string) => request<{ results: SearchResult[]; partial?: boolean }>("/search", { q }),
  source: (id: string, offset = 0) =>
    request<SourceView>(`/sources/${encodeURIComponent(id)}`, offset ? { offset } : undefined),
};
