"use client";

import { useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle, ChevronDown, ChevronRight, FileText, Info, Mail } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { formatDate, formatDateTimeShort } from "@/i18n/format";
import { cn } from "@/lib/utils";
import type { StatementItem, WikiLintView, WikiPageView } from "@/services/wikiApi";
import { WikiContext, WikiMarkdown, WikiRenderContext, pageHref } from "./WikiMarkdown";

const MAX_ALIASES = 3;
const TOC_MIN_SECTIONS = 4; // a table of contents from this many headed sections on

function Statement({ item, ids, onJump }: { item: StatementItem; ids: Set<string>; onJump: (id: string) => void }) {
  const { t } = useTranslation();
  const contradiction = item.state === "contradiction";
  const outdated = item.state === "outdated";
  const badged = item.state !== "fact";
  return (
    <div
      id={item.id ? `s-${item.id}` : undefined}
      data-state={item.state}
      className={cn(
        "my-1 flex gap-2 rounded-sm py-0.5 text-sm",
        contradiction && "border-l-4 border-amber-500 bg-amber-500/10 px-2",
        outdated && "text-muted-foreground opacity-70"
      )}
    >
      <span aria-hidden className="select-none">•</span>
      <div className="min-w-0 flex-1">
        {badged && (
          <Badge
            variant="outline"
            className={cn(
              "mr-1 px-1.5 py-0 align-middle text-[11px] font-medium",
              contradiction && "border-amber-500 bg-amber-500 text-black",
              outdated && "border-muted-foreground/50"
            )}
          >
            {contradiction && <AlertTriangle className="mr-1 h-3 w-3" aria-hidden />}
            {t(`wiki.state.${item.state}`)}
          </Badge>
        )}
        <WikiMarkdown text={item.text} className="inline [&>*]:inline" />
        {item.date && <span className="ml-1 text-xs text-muted-foreground">({item.date})</span>}
        {outdated && item.by && ids.has(item.by) && (
          <a
            href={`#s-${item.by}`}
            onClick={(e) => {
              e.preventDefault();
              onJump(item.by!);
            }}
            className="ml-2 text-xs text-blue-500 hover:underline"
          >
            {t("wiki.outdatedBy")}
          </a>
        )}
      </div>
    </div>
  );
}

export function WikiContent({ view, ctx, type, merged, onNavigate }: {
  view: WikiPageView | WikiLintView;
  ctx: WikiRenderContext;
  type?: string;
  merged?: boolean;
  onNavigate: (id: string) => void;
}) {
  const { t } = useTranslation();
  const [allAliases, setAllAliases] = useState(false);
  const ids = useMemo(() => {
    const s = new Set<string>();
    for (const sec of view.sections) for (const i of sec.items) if (i.kind === "statement" && i.id) s.add(i.id);
    return s;
  }, [view]);
  const jump = (id: string) => {
    const el = document.getElementById(`s-${id}`);
    el?.scrollIntoView({ behavior: "smooth", block: "center" });
    el?.classList.add("ring-2", "ring-blue-500");
    window.setTimeout(() => el?.classList.remove("ring-2", "ring-blue-500"), 1500);
  };
  const named = view.sections.filter((s) => s.name);
  const aliases = view.aliases ?? [];
  const shownAliases = allAliases ? aliases : aliases.slice(0, MAX_ALIASES);
  const count = view.source_count ?? 0;
  const lint = view as WikiLintView;

  return (
    <WikiContext.Provider value={ctx}>
      <article className="mx-auto w-full max-w-3xl p-4">
        {(merged || !!view.merged_from) && (
          <Alert className="mb-3">
            <Info className="h-4 w-4" aria-hidden />
            <AlertDescription>
              {view.title ? t("wiki.merged", { title: view.title }) : t("wiki.mergedNoTitle")}
            </AlertDescription>
          </Alert>
        )}
        <header className="mb-4 border-b border-border pb-3">
          <h1 className="text-2xl font-semibold text-foreground">{view.title ?? t("wiki.lint")}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
            {type && <span>{t(`wiki.types.${type}`, { defaultValue: type })}</span>}
            {view.id && type && type !== "index" && <span>{t("wiki.sourceCount", { count })}</span>}
            {"exists" in lint && lint.run_at && <span>{t("wiki.lintDate", { date: formatDateTimeShort(lint.run_at) })}</span>}
          </div>
          {aliases.length > 0 && (
            <p className="mt-1 text-sm text-muted-foreground">
              {t("wiki.aliases")}: {shownAliases.join(", ")}{" "}
              {aliases.length > MAX_ALIASES && (
                <button type="button" className="text-blue-500 hover:underline" onClick={() => setAllAliases(!allAliases)}>
                  {allAliases ? t("wiki.lessAliases") : t("wiki.moreAliases", { n: aliases.length - MAX_ALIASES })}
                </button>
              )}
            </p>
          )}
        </header>

        {"exists" in lint && lint.stale && (
          <Alert className="mb-3">
            <Info className="h-4 w-4" aria-hidden />
            <AlertDescription>{t("wiki.lintStale")}</AlertDescription>
          </Alert>
        )}

        {view.broken ? (
          <>
            <Alert variant="destructive" className="mb-3">
              <AlertTriangle className="h-4 w-4" aria-hidden />
              <AlertDescription>
                {t("wiki.brokenPage")} <span className="text-xs opacity-80">({view.broken})</span>
              </AlertDescription>
            </Alert>
            <WikiMarkdown text={view.raw ?? ""} />
          </>
        ) : (
          <>
            {named.length >= TOC_MIN_SECTIONS && (
              <nav aria-label={t("wiki.toc")} className="mb-4 rounded-md border border-border bg-muted/30 p-3 text-sm">
                <p className="mb-1 font-medium">{t("wiki.toc")}</p>
                <ul className="columns-1 gap-6 sm:columns-2">
                  {named.map((s) => (
                    <li key={s.anchor}>
                      <a
                        href={`#${s.anchor}`}
                        onClick={(e) => {
                          e.preventDefault();
                          document.getElementById(s.anchor)?.scrollIntoView({ behavior: "smooth" });
                        }}
                        className="text-blue-500 hover:underline"
                      >
                        {s.name}
                      </a>
                    </li>
                  ))}
                </ul>
              </nav>
            )}
            {view.sections.map((sec) => (
              <section key={sec.anchor} id={sec.anchor} className="mb-4">
                {sec.name && <h2 className="mb-1 mt-4 text-lg font-semibold text-foreground">{sec.name}</h2>}
                {sec.items.map((item, i) =>
                  item.kind === "statement" ? (
                    <Statement key={i} item={item} ids={ids} onJump={jump} />
                  ) : (
                    <WikiMarkdown key={i} text={item.text} />
                  )
                )}
              </section>
            ))}
          </>
        )}

        {view.backlinks && view.backlinks.length > 0 && (
          <section className="mt-6 border-t border-border pt-3" aria-label={t("wiki.backlinks")}>
            <h2 className="mb-2 text-sm font-semibold text-foreground">{t("wiki.backlinks")}</h2>
            {view.backlinks.map((g) => (
              <div key={g.type} className="mb-2">
                <p className="text-xs uppercase tracking-wide text-muted-foreground">{t(`wiki.types.${g.type}`)}</p>
                <ul className="text-sm">
                  {g.pages.map((p) => (
                    <li key={p.id}>
                      <a
                        href={pageHref(p.id)}
                        onClick={(e) => {
                          if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
                          e.preventDefault();
                          onNavigate(p.id);
                        }}
                        className="text-blue-500 hover:underline"
                      >
                        {p.title}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </section>
        )}

        {view.id && view.sources.length > 0 && !view.broken && (
          <Collapsible className="mt-4 border-t border-border pt-3">
            <CollapsibleTrigger className="group flex items-center gap-1 text-sm font-semibold text-foreground">
              <ChevronRight className="h-4 w-4 group-data-[state=open]:hidden" aria-hidden />
              <ChevronDown className="hidden h-4 w-4 group-data-[state=open]:block" aria-hidden />
              {t("wiki.sourcesOfPage")} ({view.sources.length})
            </CollapsibleTrigger>
            <CollapsibleContent>
              <ul className="mt-2 space-y-1 text-sm">
                {view.sources.map((id) => {
                  const m = view.source_meta[id];
                  const known = !view.source_meta_ok || !!m;
                  const Icon = m?.kind === "email" ? Mail : FileText;
                  return (
                    <li key={id}>
                      <button
                        type="button"
                        disabled={!known}
                        onClick={() => ctx.openSource(id)}
                        className={cn(
                          "flex w-full items-center gap-2 rounded px-1 py-0.5 text-left hover:bg-accent disabled:cursor-not-allowed disabled:opacity-60",
                          m?.deleted && "line-through"
                        )}
                      >
                        <Icon className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
                        <span className="flex-1 truncate">{m ? m.title : known ? id : t("wiki.source.unknown")}</span>
                        {m && <span className="text-xs text-muted-foreground">{t(`wiki.source.${m.kind}`, { defaultValue: "" })}</span>}
                        {m?.date && <span className="text-xs text-muted-foreground">{formatDate(m.date)}</span>}
                      </button>
                    </li>
                  );
                })}
              </ul>
            </CollapsibleContent>
          </Collapsible>
        )}
      </article>
    </WikiContext.Provider>
  );
}
