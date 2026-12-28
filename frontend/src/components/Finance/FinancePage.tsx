"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { AlertTriangle, ChevronRight, Landmark, Lock, MessageSquare, RefreshCw, SearchX } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { UserCard } from "@/components/Sidebar/UserCard";
import { WikiSourcePanel } from "@/components/Wiki/WikiSourcePanel";
import { useAuth } from "@/hooks/useAuth";
import { useIsMobile } from "@/hooks/use-mobile";
import { useFinanceResource } from "@/hooks/useFinanceResource";
import { FinanceError, financeApi } from "@/services/financeApi";
import { FinanceYears } from "./FinanceYears";
import { DepotView, FLink, InstrumentView, OverviewView, depotLabel } from "./FinanceViews";

interface Loc {
  depot: string | null;
  isin: string | null;
  tab: "current" | "years";
}

/** `/finance`, `/finance/<depot id>`, `/finance/<depot id>/<isin>`, tab `?tab=years`. The address is the state. */
function readLocation(): Loc {
  const m = window.location.pathname.match(/^\/finance(?:\/([^/]+))?(?:\/([^/]+))?\/?$/);
  const tab = new URLSearchParams(window.location.search).get("tab") === "years" ? "years" : "current";
  return { depot: m?.[1] ? decodeURIComponent(m[1]) : null, isin: m?.[2] ? decodeURIComponent(m[2]) : null, tab };
}

const NOT_FOUND = new Set(["depot_not_found", "instrument_not_found", "invalid_id"]);

export function FinancePage() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const router = useRouter();
  const allowed = user?.role === "admin" || user?.role === "haushalt";
  if (!user) return null;
  if (!allowed) {
    return (
      <div className="flex h-screen flex-col items-center justify-center gap-3 p-6 text-center" data-testid="finance-forbidden">
        <Lock className="h-10 w-10 text-muted-foreground" aria-hidden />
        <h1 className="text-lg font-semibold">{t("finance.noAccess")}</h1>
        <Button variant="outline" onClick={() => router.replace("/")}>{t("finance.backChat")}</Button>
      </div>
    );
  }
  return <FinanceShell />;
}

function FinanceShell() {
  const { t } = useTranslation();
  const router = useRouter();
  const isMobile = useIsMobile() === true;
  const [loc, setLoc] = useState<Loc | null>(null);
  const [sourceId, setSourceId] = useState<string | null>(null);
  const labels = useRef<Record<string, string>>({}); // depot id -> label, learned while browsing (breadcrumb)

  useEffect(() => {
    setLoc(readLocation());
    const onPop = () => {
      setLoc(readLocation());
      setSourceId(null);
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const nav = useCallback((href: string) => {
    if (window.location.pathname + window.location.search !== href) window.history.pushState(null, "", href);
    setLoc(readLocation());
    setSourceId(null);
  }, []);

  const forbidden = useCallback(() => router.replace("/"), [router]);
  const level = loc ? (loc.isin ? 3 : loc.depot ? 2 : 1) : 0;
  const depot = loc?.depot ?? "";
  const isin = loc?.isin ?? "";
  const years = loc?.tab === "years";
  const tabToken = loc?.tab ?? "";

  const head1 = useFinanceResource(level === 1 ? "depots" : null, () => financeApi.depots(), tabToken);
  const head2 = useFinanceResource(level === 2 ? `pos/${depot}` : null, () => financeApi.positions(depot), tabToken);
  const head3 = useFinanceResource(level === 3 ? `inst/${depot}/${isin}` : null, () => financeApi.instrument(depot, isin), tabToken);
  const yearKey = level && years ? `years/${depot}/${isin}` : null;
  const yearsRes = useFinanceResource(yearKey, () => financeApi.years(depot || undefined, isin || undefined), tabToken);

  const head = level === 1 ? head1 : level === 2 ? head2 : head3;
  if (head2.data) labels.current[String(head2.data.depot.id)] = depotLabel(head2.data.depot);
  if (head1.data) head1.data.depots.forEach((d) => (labels.current[String(d.id)] = depotLabel(d)));

  // a 403 means the role lost access: leave like the other locked pages
  const err = head.error ?? (years ? yearsRes.error : null);
  useEffect(() => {
    if (err?.status === 403) forbidden();
  }, [err, forbidden]);

  const reload = () => {
    head.reload();
    if (years) yearsRes.reload();
  };
  const fetching = head.fetching || (years && yearsRes.fetching);
  const hasData = !!head.data && (!years || !!yearsRes.data);
  const notFound = !!err && NOT_FOUND.has(err.code);

  const errText = (e: FinanceError) => (e.code === "network" ? t("finance.errors.network") : t(`finance.errors.${e.code}`, { defaultValue: t("finance.errors.generic") }));

  const headTitle =
    level === 3 && head3.data ? (head3.data.position.name ?? isin)
    : level === 2 && head2.data ? depotLabel(head2.data.depot)
    : null;
  const base = level === 3 ? `/finance/${encodeURIComponent(depot)}/${encodeURIComponent(isin)}` : level === 2 ? `/finance/${encodeURIComponent(depot)}` : "/finance";
  const panel = sourceId && (
    <WikiSourcePanel sourceId={sourceId} onOpen={setSourceId} onClose={() => setSourceId(null)} onForbidden={forbidden} />
  );

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-card">
      <header className="flex shrink-0 items-center gap-2 border-b border-border bg-background px-3 py-2 sm:px-4">
        <Landmark className="h-5 w-5 text-muted-foreground" aria-hidden />
        <h1 className="mr-auto font-semibold text-foreground">{t("finance.title")}</h1>
        <Button variant="ghost" size="sm" onClick={() => router.push("/")} className="gap-1">
          <MessageSquare className="h-4 w-4" aria-hidden />
          <span className="hidden sm:inline">{t("finance.backChat")}</span>
          <span className="sr-only sm:hidden">{t("finance.backChat")}</span>
        </Button>
        <UserCard variant="header" />
      </header>

      <div className="flex min-h-0 flex-1">
        <main className="min-w-0 flex-1 overflow-y-auto overflow-x-hidden">
          <div className="mx-auto max-w-6xl space-y-4 p-3 sm:p-4">
            {loc && !notFound && (
              <>
                <nav aria-label={t("finance.breadcrumb")} className="flex flex-wrap items-center gap-1 text-sm text-muted-foreground" data-testid="breadcrumb">
                  {level === 1 ? (
                    <span className="font-medium text-foreground">{t("finance.overview")}</span>
                  ) : (
                    <FLink href="/finance" nav={nav} testId="crumb-overview">{t("finance.overview")}</FLink>
                  )}
                  {level >= 2 && (
                    <>
                      <ChevronRight className="h-3 w-3" aria-hidden />
                      {level === 2 ? (
                        <span className="font-medium text-foreground">{headTitle ?? labels.current[depot] ?? t("finance.depot")}</span>
                      ) : (
                        <FLink href={`/finance/${encodeURIComponent(depot)}`} nav={nav} testId="crumb-depot">{labels.current[depot] ?? t("finance.depot")}</FLink>
                      )}
                    </>
                  )}
                  {level === 3 && (
                    <>
                      <ChevronRight className="h-3 w-3" aria-hidden />
                      <span className="font-medium text-foreground">{headTitle ?? isin}</span>
                    </>
                  )}
                </nav>
                <div className="flex items-center justify-between gap-2">
                  <Tabs value={loc.tab} onValueChange={(v) => nav(v === "years" ? `${base}?tab=years` : base)}>
                    <TabsList>
                      <TabsTrigger value="current">{t("finance.tabs.current")}</TabsTrigger>
                      <TabsTrigger value="years">{t("finance.tabs.years")}</TabsTrigger>
                    </TabsList>
                  </Tabs>
                  <Button variant="outline" size="sm" onClick={reload} disabled={fetching && hasData} className="gap-1" data-testid="refresh">
                    <RefreshCw className={fetching && hasData ? "h-4 w-4 animate-spin" : "h-4 w-4"} aria-hidden />
                    {fetching && hasData ? t("finance.refreshing") : t("finance.refresh")}
                  </Button>
                </div>
              </>
            )}

            {notFound && err && (
              <div className="py-8 text-center" data-testid="finance-notfound">
                <SearchX className="mx-auto h-10 w-10 text-muted-foreground" aria-hidden />
                <h2 className="mt-2 text-lg font-semibold">{level === 3 && err.code === "instrument_not_found" ? t("finance.notFound.instrument") : t("finance.notFound.depot")}</h2>
                <FLink href="/finance" nav={nav} className="mt-3 inline-block text-sm text-blue-500" testId="to-overview">{t("finance.notFound.toOverview")}</FLink>
              </div>
            )}

            {err && !notFound && err.status !== 403 && (
              <Alert variant="destructive" data-testid="finance-error">
                <AlertTriangle className="h-4 w-4" aria-hidden />
                <AlertDescription className="flex flex-col gap-2">
                  {errText(err)}
                  <Button size="sm" variant="outline" className="w-fit" onClick={reload}>{t("finance.retry")}</Button>
                </AlertDescription>
              </Alert>
            )}

            {!err && !hasData && (
              <div className="space-y-3" data-testid="finance-loading">
                <Skeleton className="h-24 w-full" />
                <Skeleton className="h-10 w-full" />
                <Skeleton className="h-10 w-full" />
              </div>
            )}

            {!notFound && hasData && (
              <>
                {level === 1 && head1.data && !years && <OverviewView view={head1.data} nav={nav} />}
                {level === 2 && head2.data && !years && <DepotView view={head2.data} depotId={depot} nav={nav} />}
                {level === 3 && head3.data && !years && <InstrumentView view={head3.data} onReceipt={setSourceId} activeSource={sourceId} />}
                {years && yearsRes.data && <FinanceYears view={yearsRes.data} />}
              </>
            )}
          </div>
        </main>
        {!isMobile && panel && <aside className="w-96 shrink-0 border-l border-border bg-background" data-testid="receipt-aside">{panel}</aside>}
      </div>

      {isMobile && (
        <Sheet open={!!sourceId} onOpenChange={(o) => !o && setSourceId(null)}>
          <SheetContent side="top" className="h-[85vh] w-full max-w-none p-0">
            <SheetTitle className="sr-only">{t("wiki.panel.title")}</SheetTitle>
            {panel}
          </SheetContent>
        </Sheet>
      )}
    </div>
  );
}
