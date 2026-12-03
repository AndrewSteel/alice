"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { AlertTriangle, BookOpen, Menu, MessageSquare, SearchX } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { UserCard } from "@/components/Sidebar/UserCard";
import { useAuth } from "@/hooks/useAuth";
import { useIsMobile } from "@/hooks/use-mobile";
import { WikiError, WikiLintView, WikiPageView, WikiTree as Tree, wikiApi } from "@/services/wikiApi";
import { WikiContent } from "./WikiContent";
import { WikiRenderContext, pageHref } from "./WikiMarkdown";
import { WikiSourcePanel } from "./WikiSourcePanel";
import { WikiTree } from "./WikiTree";

const START = "idx-start";

/** `/wiki` → start page, `/wiki/lint` → report, `/wiki/<page id>` → page. The URL is the state (bookmarks, chat links). */
function idFromLocation(): string {
  if (typeof window === "undefined") return START;
  const m = window.location.pathname.match(/^\/wiki\/([^/]+)\/?$/);
  return m ? decodeURIComponent(m[1]) : START;
}

/** PROJ-131: read-only wiki view for haushalt/admin. Guests are sent to the chat. */
export function WikiPage() {
  const { user } = useAuth();
  const router = useRouter();
  const allowed = user?.role === "admin" || user?.role === "haushalt";

  useEffect(() => {
    if (user && !allowed) router.replace("/");
  }, [user, allowed, router]);

  if (!user || !allowed) return null;
  return <WikiShell />;
}

type PageState =
  | { kind: "loading" }
  | { kind: "error" }
  | { kind: "notfound" }
  | { kind: "page"; view: WikiPageView }
  | { kind: "lint"; view: WikiLintView };

function WikiShell() {
  const { t } = useTranslation();
  const router = useRouter();
  const isMobile = useIsMobile();
  const [pageId, setPageId] = useState<string>(START);
  const [tree, setTree] = useState<Tree | null>(null);
  const [treeError, setTreeError] = useState(false);
  const [state, setState] = useState<PageState>({ kind: "loading" });
  const [sourceId, setSourceId] = useState<string | null>(null);
  const [treeOpen, setTreeOpen] = useState(false);
  const [tick, setTick] = useState(0);
  const [merged, setMerged] = useState(false); // the shown page was reached through a merged id
  const mainRef = useRef<HTMLElement>(null);

  // EC-9: a role that lost access is sent away like for other locked areas
  const forbidden = useCallback(() => router.replace("/"), [router]);

  useEffect(() => {
    setPageId(idFromLocation());
    const onPop = () => {
      setMerged(false);
      setPageId(idFromLocation());
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = useCallback((id: string) => {
    const href = id === START ? "/wiki" : pageHref(id);
    if (window.location.pathname !== href) window.history.pushState(null, "", href);
    setMerged(false);
    setPageId(id);
    setTreeOpen(false);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setTreeError(false);
    wikiApi
      .tree()
      .then((tr) => !cancelled && setTree(tr))
      .catch((e) => {
        if (cancelled) return;
        if (e instanceof WikiError && e.status === 403) forbidden();
        else setTreeError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [tick, pageId, forbidden]); // reloaded when the page changes: new commits show up (no live update)

  useEffect(() => {
    let cancelled = false;
    setState((s) => (s.kind === "page" || s.kind === "lint" ? s : { kind: "loading" }));
    const load = pageId === "lint" ? wikiApi.lint().then((v) => ({ kind: "lint", view: v }) as PageState)
      : wikiApi.page(pageId).then((v) => ({ kind: "page", view: v }) as PageState);
    load
      .then((s) => {
        if (cancelled) return;
        setState(s);
        if (s.kind === "page" && s.view.merged_from && s.view.id && s.view.id !== pageId) {
          // merged page: the URL points to the remaining page
          window.history.replaceState(null, "", pageHref(s.view.id));
          setMerged(true);
          setPageId(s.view.id);
        }
        mainRef.current?.scrollTo({ top: 0 });
      })
      .catch((e) => {
        if (cancelled) return;
        if (e instanceof WikiError && e.status === 403) forbidden();
        else if (e instanceof WikiError && e.status === 404) setState({ kind: "notfound" });
        else setState({ kind: "error" });
      });
    return () => {
      cancelled = true;
    };
  }, [pageId, tick, forbidden]);

  const view = state.kind === "page" || state.kind === "lint" ? state.view : null;
  const ctx: WikiRenderContext = useMemo(
    () => ({
      links: view?.links ?? {},
      sourceMeta: view?.source_meta ?? {},
      sourceMetaOk: view?.source_meta_ok ?? true,
      openSource: setSourceId,
      navigate,
      activeSource: sourceId,
    }),
    [view, navigate, sourceId]
  );

  const treeEl = <WikiTree tree={tree} currentId={pageId} onNavigate={navigate} onForbidden={forbidden} />;
  const panel = sourceId && (
    <WikiSourcePanel sourceId={sourceId} onOpen={setSourceId} onClose={() => setSourceId(null)} onForbidden={forbidden} />
  );

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-card">
      <header className="flex shrink-0 items-center gap-2 border-b border-border bg-background px-3 py-2 sm:px-4">
        {isMobile && (
          <Button variant="ghost" size="icon" onClick={() => setTreeOpen(true)} aria-label={t("wiki.openTree")}>
            <Menu className="h-5 w-5" aria-hidden />
          </Button>
        )}
        <BookOpen className="h-5 w-5 text-muted-foreground" aria-hidden />
        <h1 className="mr-auto font-semibold text-foreground">{t("wiki.title")}</h1>
        <Button variant="ghost" size="sm" onClick={() => router.push("/")} className="gap-1">
          <MessageSquare className="h-4 w-4" aria-hidden />
          <span className="hidden sm:inline">{t("wiki.backChat")}</span>
          <span className="sr-only sm:hidden">{t("wiki.backChat")}</span>
        </Button>
        <UserCard variant="header" />
      </header>

      <div className="flex min-h-0 flex-1">
        {!isMobile && <aside className="w-72 shrink-0 border-r border-border bg-background">{treeEl}</aside>}

        <main ref={mainRef} className="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
          {tree && tree.total === 0 && (
            <Alert className="m-4 mb-0 max-w-3xl">
              <AlertDescription>{t("wiki.building")}</AlertDescription>
            </Alert>
          )}
          {(state.kind === "error" || treeError) && (
            <Alert variant="destructive" className="m-4 max-w-3xl">
              <AlertTriangle className="h-4 w-4" aria-hidden />
              <AlertDescription className="flex flex-col gap-2">
                {t("wiki.loadError")}
                <Button size="sm" variant="outline" className="w-fit" onClick={() => setTick((n) => n + 1)}>
                  {t("wiki.retry")}
                </Button>
              </AlertDescription>
            </Alert>
          )}
          {state.kind === "loading" && (
            <div className="mx-auto max-w-3xl space-y-3 p-4">
              <Skeleton className="h-8 w-2/3" />
              <Skeleton className="h-4 w-full" />
              <Skeleton className="h-4 w-5/6" />
            </div>
          )}
          {state.kind === "notfound" && (
            <div className="mx-auto max-w-3xl p-4 text-center" data-testid="wiki-notfound">
              <SearchX className="mx-auto h-10 w-10 text-muted-foreground" aria-hidden />
              <h2 className="mt-2 text-lg font-semibold">{t("wiki.notFound")}</h2>
              <p className="text-sm text-muted-foreground">{t("wiki.notFoundHint")}</p>
              <Button className="mt-3" variant="outline" onClick={() => navigate(START)}>
                {t("wiki.toHome")}
              </Button>
            </div>
          )}
          {state.kind === "page" && (
            <WikiContent view={state.view} ctx={ctx} type={state.view.type} merged={merged} onNavigate={navigate} />
          )}
          {state.kind === "lint" &&
            (state.view.exists ? (
              <WikiContent view={state.view} ctx={ctx} onNavigate={navigate} />
            ) : (
              <p className="p-4 text-sm text-muted-foreground">{t("wiki.lintMissing")}</p>
            ))}
        </main>

        {!isMobile && panel && <aside className="w-96 shrink-0 border-l border-border bg-background">{panel}</aside>}
      </div>

      {isMobile && (
        <>
          <Sheet open={treeOpen} onOpenChange={setTreeOpen}>
            <SheetContent side="left" className="w-[85vw] max-w-sm p-0">
              <SheetTitle className="sr-only">{t("wiki.treeTitle")}</SheetTitle>
              {treeEl}
            </SheetContent>
          </Sheet>
          <Sheet open={!!sourceId} onOpenChange={(o) => !o && setSourceId(null)}>
            <SheetContent side="right" className="w-full max-w-none p-0 sm:max-w-none">
              <SheetTitle className="sr-only">{t("wiki.panel.title")}</SheetTitle>
              {panel}
            </SheetContent>
          </Sheet>
        </>
      )}
    </div>
  );
}
