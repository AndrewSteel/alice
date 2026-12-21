"use client";

import { useState } from "react";
import { Check, AlertTriangle, Cloud, ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import { Message } from "../types";
import { ToolCallMessage } from "./ToolCallMessage";
import { formatDuration, summarizeSteps } from "@/lib/steps";

interface ToolStepGroupProps {
  id: string;
  steps: Message[];
}

/**
 * PROJ-135: after a request is complete, two or more steps collapse into one line
 * ("3 steps · 4.2 s"). A click expands the individual steps (each expandable itself).
 */
export function ToolStepGroup({ id, steps }: ToolStepGroupProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const sum = summarizeSteps(steps);
  const listId = `steps-${id}`;

  return (
    <div>
      <div className="px-4 py-1.5">
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          aria-controls={listId}
          className={cn(
            "flex w-full items-center gap-2 text-left text-[14px] text-muted-foreground",
            sum.hasError && "text-destructive"
          )}
        >
          {sum.hasError ? (
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-destructive" aria-hidden="true" />
          ) : sum.hasWarning ? (
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" aria-hidden="true" />
          ) : (
            <Check className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          )}
          <span>
            {t("chat.step.group", { count: sum.count, duration: formatDuration(sum.totalMs) })}
          </span>
          {sum.hasCloud && (
            <span className="inline-flex shrink-0 items-center gap-1" title={t("chat.step.cloud")}>
              <Cloud className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="text-xs">{t("chat.step.cloud")}</span>
            </span>
          )}
          <ChevronRight
            className={cn("ml-auto h-3.5 w-3.5 shrink-0 transition-transform", open && "rotate-90")}
            aria-hidden="true"
          />
        </button>
      </div>
      {open && (
        <div id={listId}>
          {steps.map((m) => (
            <ToolCallMessage key={m.id} message={m} nested />
          ))}
        </div>
      )}
    </div>
  );
}
