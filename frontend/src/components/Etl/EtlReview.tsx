"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatNumber } from "@/i18n/format";
import { cn } from "@/lib/utils";
import { REVIEW_FLAGS, ReviewFlag, ReviewStatus, etlApi } from "@/services/etlApi";
import { EmptyState, FilterSelect, PAGE_SIZE, Pager, SourceTitle, useEtl, useEtlData } from "./EtlCommon";
import { ReviewDate, reviewShort } from "./EtlReviewSection";

/** Area "Prüfbedarf" (PROJ-176): count per flag, list of cases with filter, search and pages (AK-1–9, AK-17). */
export function EtlReview() {
  const { t } = useTranslation();
  const { openSource } = useEtl();
  const [flag, setFlag] = useState<ReviewFlag | "">("");
  const [status, setStatus] = useState<ReviewStatus>("open");
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const id = window.setTimeout(() => {
      setQ(qInput.trim());
      setOffset(0);
    }, 300);
    return () => window.clearTimeout(id);
  }, [qInput]);

  const counts = useEtlData(() => etlApi.reviewCounts(), "counts", "register");
  const list = useEtlData(() => etlApi.reviewItems(flag, status, q, PAGE_SIZE, offset), JSON.stringify([flag, status, q, offset]), "register");
  const c = counts.data;

  return (
    <section className="space-y-3" aria-label={t("etl.review.title")} data-testid="etl-review">
      <p className="text-sm text-muted-foreground">{t("etl.review.intro")}</p>
      {!c ? (
        <Skeleton className="h-20 w-full" />
      ) : (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4" data-testid="etl-review-counts">
          {REVIEW_FLAGS.map((f) => (
            <button
              key={f}
              type="button"
              aria-pressed={flag === f}
              data-flag={f}
              onClick={() => {
                setFlag(flag === f ? "" : f);
                setOffset(0);
              }}
              className={cn(
                "flex items-center justify-between gap-2 rounded-md border p-2 text-left text-sm hover:bg-accent/50",
                flag === f && "border-primary bg-accent/50"
              )}
            >
              <span className="min-w-0 break-words">{t(`etl.review.flags.${f}`)}</span>
              <Badge variant={c.flags[f].open > 0 ? "default" : "outline"} data-testid={`etl-review-count-${f}`}>
                {formatNumber(c.flags[f].open)}
              </Badge>
            </button>
          ))}
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        <FilterSelect
          label={t("etl.review.statusFilter")}
          value={status}
          onChange={(v) => {
            setStatus((v || "open") as ReviewStatus);
            setOffset(0);
          }}
          options={[
            { value: "open", label: t("etl.review.status.open") },
            { value: "checked", label: t("etl.review.status.checked") },
            { value: "all", label: t("etl.review.status.all") },
          ]}
        />
        {flag && (
          <Button size="sm" variant="ghost" className="h-8" onClick={() => setFlag("")}>
            {t("etl.review.allFlags")}
          </Button>
        )}
        <Input
          value={qInput}
          onChange={(e) => setQInput(e.target.value)}
          placeholder={t("etl.filters.search")}
          aria-label={t("etl.filters.searchAria")}
          className="h-8 w-full text-xs sm:w-[220px]"
          maxLength={200}
        />
      </div>

      {list.loading && !list.data ? (
        <Skeleton className="h-32 w-full" />
      ) : !list.data ? (
        <EmptyState text={t("etl.loadFailed")} />
      ) : list.data.items.length === 0 ? (
        <EmptyState text={status === "open" && !q ? t("etl.review.empty") : t("etl.list.empty")} />
      ) : (
        <>
          <p className="text-sm text-muted-foreground">{t("etl.list.total", { n: list.data.total })}</p>
          <ul className="space-y-2" data-testid="etl-review-list">
            {list.data.items.map((it) => (
              <li key={`${it.id}/${it.flag}`} className="rounded-md border p-2 text-sm" data-flag={it.flag}>
                <button
                  type="button"
                  className="block w-full text-left text-primary hover:underline"
                  onClick={() => openSource(it.id)}
                >
                  <SourceTitle title={it.title} id={it.id} />
                </button>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-1 text-xs text-muted-foreground">
                  <span className="font-mono">{it.id}</span>
                  <span>{it.type ? t(`etl.review.types.${it.type}`, { defaultValue: it.type }) : "--"}</span>
                  <ReviewDate value={it.document_date} />
                  <Badge variant="outline">{t(`etl.review.flags.${it.flag}`)}</Badge>
                  {it.checked && (
                    <Badge variant="secondary">
                      {t("etl.review.checkedBy", { name: it.checked_by })}
                    </Badge>
                  )}
                </div>
                <p className="break-words pt-1 [overflow-wrap:anywhere]">{reviewShort(t, it)}</p>
              </li>
            ))}
          </ul>
          <Pager total={list.data.total} offset={offset} limit={PAGE_SIZE} onChange={setOffset} />
        </>
      )}
    </section>
  );
}
