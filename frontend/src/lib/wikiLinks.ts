/**
 * PROJ-132: Alice may link `/wiki/<page-id>` in an answer only for pages a wiki tool delivered in this
 * conversation (the server announces them with a `wiki_pages` stream event). Any other `/wiki/` link in an answer
 * is shown as plain text, so an invented page id never becomes a dead link.
 *
 * The ids are kept per session in sessionStorage, so the links survive a page reload of the same tab.
 */
const KEY = "alice.wikiPages";
const WIKI_HREF = /^\/wiki\/([A-Za-z0-9_-]{1,64})$/;

type Store = Record<string, string[]>;

function read(): Store {
  if (typeof window === "undefined") return {};
  try {
    const raw = window.sessionStorage.getItem(KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    return parsed && typeof parsed === "object" ? (parsed as Store) : {};
  } catch {
    return {};
  }
}

export function addWikiPages(sessionId: string, ids: string[]): void {
  if (typeof window === "undefined" || !sessionId || ids.length === 0) return;
  const store = read();
  store[sessionId] = Array.from(new Set([...(store[sessionId] ?? []), ...ids]));
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify(store));
  } catch {
    // storage full or blocked: links then fall back to plain text
  }
}

/** The page id of a `/wiki/<id>` href, or null if the href is not a wiki link. */
export function wikiPageIdOf(href: string | undefined): string | null {
  const m = href ? WIKI_HREF.exec(href) : null;
  return m ? m[1] : null;
}

export function isWikiPageDelivered(sessionId: string | null, pageId: string): boolean {
  return !!sessionId && (read()[sessionId] ?? []).includes(pageId);
}
