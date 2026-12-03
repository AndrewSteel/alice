"use client";

import { createContext, useContext } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { useTranslation } from "react-i18next";
import { FileText, Mail } from "lucide-react";
import { formatDate } from "@/i18n/format";
import { cn } from "@/lib/utils";
import type { LinkInfo, SourceMeta } from "@/services/wikiApi";

export interface WikiRenderContext {
  links: Record<string, LinkInfo>;
  sourceMeta: Record<string, SourceMeta>;
  /** false: the register could not be reached, chips then show the source id only */
  sourceMetaOk: boolean;
  openSource: (id: string) => void;
  navigate: (pageId: string) => void;
  activeSource?: string | null;
}

export const WikiContext = createContext<WikiRenderContext>({
  links: {},
  sourceMeta: {},
  sourceMetaOk: true,
  openSource: () => {},
  navigate: () => {},
});

/** The LLM writes the content: only src:, page: and http(s): are ever turned into links. */
export function wikiUrlTransform(url: string): string {
  return /^(src:|page:|https?:)/i.test(url) ? url : "";
}

export function pageHref(id: string): string {
  return id === "lint" ? "/wiki/lint" : `/wiki/${encodeURIComponent(id)}`;
}

export function SourceChip({ id }: { id: string }) {
  const { t } = useTranslation();
  const ctx = useContext(WikiContext);
  const meta = ctx.sourceMeta[id];
  const known = !ctx.sourceMetaOk || !!meta;
  if (!known) {
    return (
      <span className="mx-0.5 inline-flex items-center rounded-full border border-dashed border-border px-1.5 py-0 text-[11px] text-muted-foreground">
        {t("wiki.source.unknown")}
      </span>
    );
  }
  const Icon = meta?.kind === "email" ? Mail : FileText;
  return (
    <button
      type="button"
      title={meta ? meta.title : id}
      aria-label={`${t("wiki.source.open")}: ${meta?.title ?? id}`}
      onClick={() => ctx.openSource(id)}
      className={cn(
        "mx-0.5 inline-flex items-center gap-1 rounded-full border border-border bg-muted/60 px-1.5 py-0 align-baseline text-[11px] text-muted-foreground transition-colors hover:bg-accent hover:text-foreground",
        ctx.activeSource === id && "border-blue-500 text-foreground",
        meta?.deleted && "line-through"
      )}
    >
      <Icon className="h-3 w-3" aria-hidden />
      <span>{meta ? (meta.date ? formatDate(meta.date) : t(`wiki.source.${meta.kind}`, { defaultValue: "" })) : id}</span>
    </button>
  );
}

function Anchor({ href, children }: { href?: string; children?: React.ReactNode }) {
  const ctx = useContext(WikiContext);
  if (!href) return <span>{children}</span>;
  if (/^src:/i.test(href)) return <SourceChip id={href.slice(4)} />;
  if (/^page:/i.test(href)) {
    const info = ctx.links[href.slice(5)];
    if (!info?.exists || !info.target) return <span>{children}</span>; // broken link: plain text
    const target = info.target;
    return (
      <a
        href={pageHref(target)}
        onClick={(e) => {
          if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
          e.preventDefault();
          ctx.navigate(target);
        }}
        className="text-blue-500 underline-offset-2 hover:underline"
      >
        {children}
      </a>
    );
  }
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="text-blue-500 underline-offset-2 hover:underline">
      {children}
    </a>
  );
}

/** Markdown without HTML or script: raw HTML is not rendered, images are dropped, links are filtered. */
export function WikiMarkdown({ text, className }: { text: string; className?: string }) {
  return (
    <div
      className={cn(
        "prose prose-sm max-w-none break-words text-foreground dark:prose-invert prose-p:my-1 prose-ul:my-1 prose-li:my-0 prose-headings:mb-1 prose-headings:mt-3",
        className
      )}
    >
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={wikiUrlTransform}
        components={{ a: Anchor, img: () => null }}
      >
        {text}
      </ReactMarkdown>
    </div>
  );
}
