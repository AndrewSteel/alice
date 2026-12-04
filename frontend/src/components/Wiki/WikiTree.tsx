"use client";

import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle, ChevronDown, ChevronRight, ClipboardCheck, Home, Search, X } from "lucide-react";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDateTimeShort } from "@/i18n/format";
import { cn } from "@/lib/utils";
import { SearchResult, WikiError, WikiTree as Tree, wikiApi } from "@/services/wikiApi";
import { pageHref } from "./WikiMarkdown";

interface Props {
  tree: Tree | null;
  currentId: string;
  onNavigate: (id: string) => void;
  onForbidden: () => void;
}

function Highlight({ s }: { s: SearchResult["snippet"] }) {
  if (s.start === null || s.end === null) return <>{s.text}</>;
  return (
    <>
      {s.text.slice(0, s.start)}
      <mark className="rounded bg-yellow-300/40 px-0.5 text-foreground">{s.text.slice(s.start, s.end)}</mark>
      {s.text.slice(s.end)}
    </>
  );
}

function Row({ href, id, active, onNavigate, children, className }: {
  href: string; id: string; active: boolean; onNavigate: (id: string) => void; children: React.ReactNode; className?: string;
}) {
  return (
    <a
      href={href}
      aria-current={active ? "page" : undefined}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
        e.preventDefault();
        onNavigate(id);
      }}
      className={cn(
        "flex w-full items-center gap-1.5 rounded-md px-2 py-1 text-left text-sm text-foreground hover:bg-accent",
        active && "bg-accent font-medium",
        className
      )}
    >
      {children}
    </a>
  );
}

export function WikiTree({ tree, currentId, onNavigate, onForbidden }: Props) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[] | null>(null);
  const [searchState, setSearchState] = useState<"idle" | "loading" | "error">("idle");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const seq = useRef(0);
  const [partial, setPartial] = useState(false);

  // search while typing from 2 characters on (AK-11)
  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) {
      seq.current++;
      setResults(null);
      setPartial(false);
      setSearchState("idle");
      return;
    }
    const mine = ++seq.current;
    setSearchState("loading");
    const timer = window.setTimeout(async () => {
      try {
        const r = await wikiApi.search(q);
        if (mine !== seq.current) return;
        setResults(r.results);
        setPartial(!!r.partial);
        setSearchState("idle");
      } catch (e) {
        if (mine !== seq.current) return;
        if (e instanceof WikiError && e.status === 403) onForbidden();
        setSearchState("error");
      }
    }, 200);
    return () => window.clearTimeout(timer);
  }, [query, onForbidden]);

  // the folder of the shown page is open
  useEffect(() => {
    if (!tree) return;
    const f = tree.folders.find((x) => x.pages.some((p) => p.id === currentId));
    if (f) setOpen((o) => (o[f.type] ? o : { ...o, [f.type]: true }));
  }, [tree, currentId]);

  return (
    <nav aria-label={t("wiki.treeTitle")} className="flex h-full min-h-0 flex-col">
      <div className="relative shrink-0 p-2">
        <Search className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("wiki.search.placeholder")}
          aria-label={t("wiki.search.placeholder")}
          className="pl-8 pr-8"
        />
        {query && (
          <button
            type="button"
            aria-label={t("wiki.search.clear")}
            onClick={() => setQuery("")}
            className="absolute right-4 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
          >
            <X className="h-4 w-4" aria-hidden />
          </button>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
        {results !== null || searchState !== "idle" ? (
          <div role="region" aria-label={t("wiki.search.placeholder")} data-testid="wiki-search-results">
            {searchState === "loading" && results === null && <p className="px-2 py-1 text-sm text-muted-foreground">{t("wiki.search.loading")}</p>}
            {searchState === "error" && <p className="px-2 py-1 text-sm text-destructive">{t("wiki.search.error")}</p>}
            {results !== null && results.length === 0 && searchState !== "error" && (
              <p className="px-2 py-1 text-sm text-muted-foreground">{t("wiki.search.none")}</p>
            )}
            {partial && results !== null && results.length > 0 && (
              <p className="px-2 py-1 text-sm font-medium" data-testid="wiki-search-partial">{t("wiki.search.partial")}</p>
            )}
            <ul className="space-y-1">
              {(results ?? []).map((r) => (
                <li key={r.id}>
                  <Row href={pageHref(r.id)} id={r.id} active={r.id === currentId} onNavigate={onNavigate} className="flex-col items-start gap-0.5">
                    <span className="text-[11px] uppercase tracking-wide text-muted-foreground">{t(`wiki.types.${r.type}`, { defaultValue: r.type })}</span>
                    <span className="flex items-center gap-1 font-medium">
                      {r.broken && <AlertTriangle className="h-3.5 w-3.5 text-amber-500" aria-label={t("wiki.brokenIcon")} />}
                      {r.title}
                    </span>
                    <span className="line-clamp-2 text-xs text-muted-foreground"><Highlight s={r.snippet} /></span>
                    {r.missing && r.missing.length > 0 && (
                      <span className="text-xs text-amber-600">{t("wiki.search.missing", { words: r.missing.join(", ") })}</span>
                    )}
                  </Row>
                </li>
              ))}
            </ul>
          </div>
        ) : !tree ? (
          <div className="space-y-2 p-2">
            <Skeleton className="h-6 w-full" />
            <Skeleton className="h-6 w-5/6" />
            <Skeleton className="h-6 w-4/6" />
          </div>
        ) : (
          <ul className="space-y-0.5">
            <li>
              <Row href="/wiki" id={tree.start} active={currentId === tree.start} onNavigate={onNavigate}>
                <Home className="h-4 w-4 shrink-0" aria-hidden />
                {t("wiki.home")}
              </Row>
            </li>
            {tree.folders.map((f) => {
              const isOpen = !!open[f.type];
              return (
                <li key={f.type}>
                  <div className="flex items-center">
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      aria-label={t(`wiki.types.${f.type}`)}
                      onClick={() => setOpen((o) => ({ ...o, [f.type]: !isOpen }))}
                      className="rounded p-1 text-muted-foreground hover:text-foreground"
                    >
                      {isOpen ? <ChevronDown className="h-4 w-4" aria-hidden /> : <ChevronRight className="h-4 w-4" aria-hidden />}
                    </button>
                    <Row
                      href={pageHref(f.index_id)}
                      id={f.index_id}
                      active={currentId === f.index_id}
                      onNavigate={(id) => {
                        setOpen((o) => ({ ...o, [f.type]: true }));
                        onNavigate(id);
                      }}
                    >
                      <span className="flex-1 truncate">{t(`wiki.types.${f.type}`)}</span>
                      <span className="text-xs text-muted-foreground">({f.count})</span>
                    </Row>
                  </div>
                  {isOpen && (
                    <ul className="ml-6 border-l border-border pl-1">
                      {f.pages.map((p) => (
                        <li key={p.id}>
                          <Row href={pageHref(p.id)} id={p.id} active={currentId === p.id} onNavigate={onNavigate}>
                            {p.broken && <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" aria-label={t("wiki.brokenIcon")} />}
                            <span className="truncate">{p.title}</span>
                          </Row>
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {tree && (
        <div className="shrink-0 border-t border-border p-2">
          <Row href="/wiki/lint" id="lint" active={currentId === "lint"} onNavigate={onNavigate}>
            <ClipboardCheck className="h-4 w-4 shrink-0" aria-hidden />
            <span className="flex-1 truncate">{t("wiki.lint")}</span>
            {tree.lint.run_at && <span className="text-xs text-muted-foreground">{formatDateTimeShort(tree.lint.run_at)}</span>}
          </Row>
        </div>
      )}
    </nav>
  );
}
