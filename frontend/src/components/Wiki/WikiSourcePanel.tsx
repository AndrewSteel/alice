"use client";

import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { AlertTriangle, FileText, Mail, X } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ThumbnailImage } from "@/components/Vision/ThumbnailImage";
import { formatDate } from "@/i18n/format";
import { SourceView, WikiError, wikiApi } from "@/services/wikiApi";
import { WikiContext, WikiMarkdown } from "./WikiMarkdown";

/** Mail addresses come as text, objects or lists of both. */
function address(v: unknown): string {
  if (!v) return "";
  if (Array.isArray(v)) return v.map(address).filter(Boolean).join(", ");
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    const name = o.name ? String(o.name) : "";
    const mail = o.address ? String(o.address) : "";
    return name && mail ? `${name} <${mail}>` : name || mail;
  }
  return String(v);
}

export function WikiSourcePanel({ sourceId, onOpen, onClose, onForbidden }: {
  sourceId: string;
  onOpen: (id: string) => void;
  onClose: () => void;
  onForbidden: () => void;
}) {
  const { t } = useTranslation();
  const [view, setView] = useState<SourceView | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<"load" | "notfound" | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setView(null);
    setText("");
    setError(null);
    wikiApi
      .source(sourceId)
      .then((v) => {
        if (cancelled) return;
        setView(v);
        setText(v.details?.text ?? "");
      })
      .catch((e) => {
        if (cancelled) return;
        if (e instanceof WikiError && e.status === 403) onForbidden();
        setError(e instanceof WikiError && e.status === 404 ? "notfound" : "load");
      });
    return () => {
      cancelled = true;
    };
  }, [sourceId, reload, onForbidden]);

  const more = useCallback(async () => {
    const next = view?.details?.next_offset;
    if (!next) return;
    setLoadingMore(true);
    try {
      const v = await wikiApi.source(sourceId, next);
      setText((cur) => `${cur}\n\n${v.details?.text ?? ""}`);
      setView((cur) => (cur ? { ...cur, details: { ...cur.details!, text_truncated: v.details?.text_truncated, next_offset: v.details?.next_offset } } : cur));
    } catch {
      setError("load");
    } finally {
      setLoadingMore(false);
    }
  }, [view, sourceId]);

  const d = view?.details;
  const head = view?.head;
  const kind = d?.kind ?? head?.kind ?? "document";
  const title = d?.title || head?.title || sourceId;
  const Icon = kind === "email" ? Mail : FileText;

  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="wiki-source-panel">
      <div className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-2">
        <Icon className="h-4 w-4 text-muted-foreground" aria-hidden />
        <h2 className="flex-1 text-sm font-semibold text-foreground">{t("wiki.panel.title")}</h2>
        <Button variant="ghost" size="icon" onClick={onClose} aria-label={t("wiki.panel.close")}>
          <X className="h-4 w-4" aria-hidden />
        </Button>
      </div>
      <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
        {error && (
          <Alert variant="destructive">
            <AlertTriangle className="h-4 w-4" aria-hidden />
            <AlertDescription className="flex flex-col gap-2">
              {error === "notfound" ? t("wiki.panel.notFound") : t("wiki.panel.loadError")}
              {error === "load" && (
                <Button size="sm" variant="outline" className="w-fit" onClick={() => setReload((n) => n + 1)}>
                  {t("wiki.retry")}
                </Button>
              )}
            </AlertDescription>
          </Alert>
        )}
        {!view && !error && (
          <div className="space-y-2">
            <Skeleton className="h-32 w-full" />
            <Skeleton className="h-5 w-3/4" />
            <Skeleton className="h-20 w-full" />
          </div>
        )}
        {view && (
          <>
            {view.deleted && (
              <Alert>
                <AlertTriangle className="h-4 w-4" aria-hidden />
                <AlertDescription>{t("wiki.panel.deletedNotice")}</AlertDescription>
              </Alert>
            )}
            {!view.deleted && (
              <ThumbnailImage sourceId={sourceId} alt={title} className="max-h-56 w-full rounded-md border border-border object-contain" />
            )}
            <div>
              <h3 className="text-base font-semibold text-foreground">{title}</h3>
              <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <Badge variant="outline">{t(`wiki.source.${kind}`, { defaultValue: kind })}</Badge>
                {head?.date && <span>{formatDate(head.date)}</span>}
              </div>
            </div>
            {d?.mail && (
              <dl className="grid grid-cols-[auto_1fr] gap-x-2 text-sm">
                {!!address(d.mail.from) && (<><dt className="text-muted-foreground">{t("wiki.panel.from")}</dt><dd className="break-words">{address(d.mail.from)}</dd></>)}
                {!!address(d.mail.to) && (<><dt className="text-muted-foreground">{t("wiki.panel.to")}</dt><dd className="break-words">{address(d.mail.to)}</dd></>)}
              </dl>
            )}
            {(d?.notes ?? []).map((n, i) => (
              <Alert key={i}>
                <AlertDescription>{n}</AlertDescription>
              </Alert>
            ))}
            {d?.summary && (
              <section>
                <h4 className="mb-1 text-sm font-semibold">{t("wiki.panel.summary")}</h4>
                <p className="text-sm text-foreground">{d.summary}</p>
              </section>
            )}
            {text && (
              <section>
                <h4 className="mb-1 text-sm font-semibold">{t("wiki.panel.text")}</h4>
                <WikiContext.Provider value={{ links: {}, sourceMeta: {}, sourceMetaOk: true, openSource: () => {}, navigate: () => {} }}>
                  <WikiMarkdown text={text} />
                </WikiContext.Provider>
                {d?.text_truncated && (
                  <div className="mt-2 flex items-center gap-2 text-sm text-muted-foreground">
                    <span>{t("wiki.panel.truncated")}</span>
                    {d.next_offset ? (
                      <Button size="sm" variant="outline" disabled={loadingMore} onClick={more}>
                        {t("wiki.panel.loadMore")}
                      </Button>
                    ) : null}
                  </div>
                )}
              </section>
            )}
            {(d?.attachments?.length ?? 0) > 0 && (
              <section>
                <h4 className="mb-1 text-sm font-semibold">{t("wiki.panel.attachments")}</h4>
                <ul className="space-y-1 text-sm">
                  {d!.attachments!.filter((a) => a.source_id).map((a) => (
                    <li key={a.source_id}>
                      <button type="button" className="flex items-center gap-1 text-blue-500 hover:underline" onClick={() => onOpen(a.source_id!)}>
                        <FileText className="h-4 w-4" aria-hidden />
                        {view.related?.[a.source_id!]?.title ?? a.filename ?? a.source_id}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {(d?.parent_mails?.length ?? 0) > 0 && (
              <section>
                <h4 className="mb-1 text-sm font-semibold">{t("wiki.panel.parents")}</h4>
                <ul className="space-y-1 text-sm">
                  {d!.parent_mails!.map((p) => (
                    <li key={p.source_id}>
                      <button type="button" className="flex items-center gap-1 text-blue-500 hover:underline" onClick={() => onOpen(p.source_id)}>
                        <Mail className="h-4 w-4" aria-hidden />
                        {view.related?.[p.source_id]?.title ?? p.title ?? p.source_id}
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {head?.path && (
              <p className="break-all text-xs text-muted-foreground">
                {t("wiki.panel.path")}: <code>{head.path}</code>
              </p>
            )}
          </>
        )}
      </div>
    </div>
  );
}
