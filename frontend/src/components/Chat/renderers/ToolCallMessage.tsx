"use client";

import { useState } from "react";
import { Loader2, Check, AlertTriangle, Cloud, ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import { Message } from "../types";
import {
  argLabel,
  argScalar,
  cloudProvider,
  formatDuration,
  isPlainObject,
  stepLabel,
  stepPartLines,
  stepWarn,
  stepSummaryText,
  toolDisplayName,
} from "@/lib/steps";

interface ToolCallMessageProps {
  message: Message;
  /** Rendered inside a step group: a little indented. */
  nested?: boolean;
}

/** One argument value: lists comma-separated, nested objects as an indented sub-list (AK-4). */
function ArgValue({ message, value }: { message: Message; value: unknown }) {
  if (Array.isArray(value)) {
    return <>{value.map((v) => (isPlainObject(v) ? JSON.stringify(v) : argScalar(v))).join(", ")}</>;
  }
  if (isPlainObject(value)) {
    return <ArgList message={message} args={value} nestedList />;
  }
  return <>{argScalar(value)}</>;
}

function ArgList({
  message,
  args,
  nestedList = false,
}: {
  message: Message;
  args: Record<string, unknown>;
  nestedList?: boolean;
}) {
  const entries = Object.entries(args);
  return (
    <ul className={cn("space-y-0.5", nestedList && "ml-4 mt-0.5")}>
      {entries.map(([field, value]) => (
        <li key={field} className="break-words">
          <span className="font-medium">{nestedList ? field : argLabel(message, field)}: </span>
          {/* React escapes the text: Markdown / HTML in values stays plain text (EC-8) */}
          <ArgValue message={message} value={value} />
        </li>
      ))}
    </ul>
  );
}

/**
 * Tool calls render as a dezent, kompakter Fließtext-Block (14px / gray-400).
 * PROJ-135: the line can be expanded (click / Enter / Space) and then shows tool,
 * arguments, result and duration. All texts come from the i18n layer.
 */
export function ToolCallMessage({ message, nested = false }: ToolCallMessageProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const { toolName, toolStatus, step } = message;
  const label = stepLabel(message) || toolName || t("chat.tool.runningFallback");
  // Default to a running spinner if status is missing (defensive: e.g. malformed
  // SSE payload or a future session-restore path that omits the field).
  const effectiveStatus = toolStatus ?? "running";
  const expandable = step?.hasDetails === true;
  const isCloud = step?.cloud === true;
  const provider = cloudProvider(message);
  const args = step?.args && Object.keys(step.args).length > 0 ? step.args : undefined;
  const done = effectiveStatus !== "running";
  const warn = stepWarn(message);
  const partLines = warn ? stepPartLines(message) : [];
  const detailId = `step-${message.id}`;

  const line = (
    <>
      {effectiveStatus === "running" && (
        <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" aria-hidden="true" />
      )}
      {effectiveStatus === "done" && warn && (
        <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" aria-hidden="true" />
      )}
      {effectiveStatus === "done" && !warn && (
        <Check className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
      )}
      {effectiveStatus === "error" && (
        <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-destructive" aria-hidden="true" />
      )}
      <span className="break-words">{label}</span>
      {isCloud && (
        <span className="inline-flex shrink-0 items-center gap-1" title={t("chat.step.cloud")}>
          <Cloud className="h-3.5 w-3.5" aria-hidden="true" />
          <span className="text-xs">{t("chat.step.cloud")}</span>
        </span>
      )}
      {expandable && (
        <ChevronRight
          className={cn("ml-auto h-3.5 w-3.5 shrink-0 transition-transform", open && "rotate-90")}
          aria-hidden="true"
        />
      )}
    </>
  );

  return (
    <div className={cn("px-4 py-1.5", nested && "pl-8")}>
      {expandable ? (
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          aria-expanded={open}
          aria-controls={detailId}
          className={cn(
            "flex w-full items-center gap-2 text-left text-[14px] text-muted-foreground",
            effectiveStatus === "error" && "text-destructive"
          )}
          aria-live="polite"
        >
          {line}
        </button>
      ) : (
        <div
          className={cn(
            "flex items-center gap-2 text-[14px] text-muted-foreground",
            effectiveStatus === "error" && "text-destructive"
          )}
          aria-live="polite"
        >
          {line}
        </div>
      )}
      {expandable && open && (
        <div
          id={detailId}
          className="mt-1.5 space-y-1.5 rounded-md border border-border bg-card/50 p-2.5 text-[13px] text-muted-foreground"
        >
          <div>
            <span className="font-medium">{t("chat.step.toolLabel")}: </span>
            {toolDisplayName(message)}
          </div>
          {isCloud && provider && (
            <div>
              <span className="font-medium">{t("chat.step.providerLabel")}: </span>
              {provider}
            </div>
          )}
          <div>
            <span className="font-medium">{t("chat.step.argsLabel")}: </span>
            {args ? (
              <ArgList message={message} args={args} />
            ) : step?.argsRaw ? (
              <span className="break-words">{step.argsRaw}</span>
            ) : (
              <span>{t("chat.step.noArgs")}</span>
            )}
          </div>
          {done ? (
            <>
              <div className={cn(effectiveStatus === "error" && "text-destructive")}>
                <span className="font-medium">
                  {warn ? t("chat.step.reasonLabel") : t("chat.step.resultLabel")}:{" "}
                </span>
                {stepSummaryText(message) || t("chat.step.noResult")}
                {partLines.length > 0 && (
                  <ul className="mt-0.5 space-y-0.5">
                    {partLines.map((line, i) => (
                      <li key={i} className="break-words">
                        {line}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              {step?.durationMs !== undefined && (
                <div>
                  <span className="font-medium">{t("chat.step.durationLabel")}: </span>
                  {formatDuration(step.durationMs)}
                </div>
              )}
            </>
          ) : (
            <div>{t("chat.step.running")}</div>
          )}
        </div>
      )}
    </div>
  );
}
