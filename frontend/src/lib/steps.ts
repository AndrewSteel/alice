import type { Message, OutcomePart, StepDetail } from "@/components/Chat/types";
import i18n, { intlLocale } from "@/i18n/config";

// PROJ-135: helpers for the agent steps of the chat (tool calls). The backend
// sends language-neutral keys + parameters; the texts are built here from the
// i18n layer, so they always follow the current language setting.

/** Placeholder the backend sends for credentials (shown as "hidden"). */
export const HIDDEN_VALUE = "[hidden]";

type Params = Record<string, unknown> | undefined;

function asParams(p: unknown): Params {
  return p && typeof p === "object" && !Array.isArray(p)
    ? (p as Record<string, unknown>)
    : undefined;
}

export function stepFromStart(
  tool: string,
  status: string | undefined,
  info:
    | {
        id?: string;
        origin?: "own" | "mcp" | "ha_fast";
        args?: Record<string, unknown>;
        argsRaw?: string;
        statusKey?: string | null;
        statusParams?: Record<string, unknown>;
        cloud?: boolean;
        provider?: string;
        startedAt?: number;
      }
    | undefined,
  createdAt: number
): StepDetail {
  return {
    id: info?.id,
    origin: info?.origin,
    args: info?.args,
    argsRaw: info?.argsRaw,
    statusKey: info?.statusKey,
    statusParams: info?.statusParams,
    statusText: status,
    cloud: info?.cloud === true,
    provider: info?.provider,
    startedAt: info?.startedAt ?? createdAt,
    // Streams without the new fields: nothing to expand (as before).
    hasDetails: info !== undefined && info.id !== undefined,
  };
}

export function stepWithEnd(
  step: StepDetail | undefined,
  summary: string | undefined,
  info:
    | {
        ok?: boolean;
        durationMs?: number;
        summaryKey?: string | null;
        summaryParams?: Record<string, unknown>;
        errorKey?: string | null;
        errorParams?: Record<string, unknown>;
        outcome?: "not_executed" | "partial";
        outcomeReason?: string;
        outcomeParts?: OutcomePart[];
      }
    | undefined
): StepDetail {
  const base: StepDetail = step ?? { hasDetails: false };
  const startedAt = base.startedAt;
  return {
    ...base,
    ok: info?.ok,
    summaryText: summary,
    summaryKey: info?.summaryKey,
    summaryParams: info?.summaryParams,
    errorKey: info?.errorKey,
    errorParams: info?.errorParams,
    outcome: info?.outcome,
    outcomeReason: info?.outcomeReason,
    outcomeParts: info?.outcomeParts,
    durationMs: info?.durationMs,
    endedAt:
      startedAt !== undefined && info?.durationMs !== undefined
        ? startedAt + info.durationMs
        : Date.now(),
  };
}

/** Stored steps (alice.messages.tool_calls, only entries with details) → tool_call messages. */
export function storedStepMessages(
  steps: Array<Record<string, unknown>> | null | undefined,
  createdAt: number,
  newId: () => string
): Message[] {
  if (!Array.isArray(steps)) return [];
  return steps.map((s) => {
    const ok = s.ok !== false;
    const startedAt = typeof s.started_at === "number" ? s.started_at : createdAt;
    const durationMs = typeof s.duration_ms === "number" ? s.duration_ms : undefined;
    const step: StepDetail = {
      id: typeof s.id === "string" ? s.id : undefined,
      origin: s.origin as StepDetail["origin"],
      args: asParams(s.arguments),
      argsRaw: typeof s.args_raw === "string" ? s.args_raw : undefined,
      statusKey: (s.status_key as string | null | undefined) ?? null,
      statusParams: asParams(s.status_params),
      statusText: typeof s.status_text === "string" ? s.status_text : undefined,
      summaryKey: (s.summary_key as string | null | undefined) ?? null,
      summaryParams: asParams(s.summary_params),
      summaryText: typeof s.summary_text === "string" ? s.summary_text : undefined,
      errorKey: (s.error_key as string | null | undefined) ?? null,
      errorParams: asParams(s.error_params),
      outcome: s.outcome === "not_executed" || s.outcome === "partial" ? s.outcome : undefined,
      outcomeReason: typeof s.outcome_reason === "string" ? s.outcome_reason : undefined,
      outcomeParts: Array.isArray(s.outcome_parts) ? (s.outcome_parts as OutcomePart[]) : undefined,
      ok,
      durationMs,
      startedAt,
      endedAt: durationMs !== undefined ? startedAt + durationMs : undefined,
      cloud: s.cloud === true,
      provider: typeof s.provider === "string" ? s.provider : undefined,
      hasDetails: true,
    };
    return {
      id: newId(),
      role: "tool_call" as const,
      content: "",
      createdAt: startedAt,
      toolName: typeof s.tool === "string" ? s.tool : undefined,
      toolStatus: ok ? ("done" as const) : ("error" as const),
      step,
    };
  });
}

// ---------- Texts ----------

function lookup(prefix: string, key: string | null | undefined, params: Params, fallback: string): string {
  if (!key) return fallback;
  const full = `${prefix}.${key}`;
  if (!i18n.exists(full)) return fallback;
  return i18n.t(full, { ...(params ?? {}) }) as string;
}

/** Text of the compact line while the step runs (and the fallback when nothing else is known). */
export function stepStatusText(m: Message): string {
  const st = m.step;
  const legacy = st?.statusText ?? m.content ?? "";
  if (!st || !st.statusKey) return legacy;
  const full = `chat.step.status.${st.statusKey}`;
  if (i18n.exists(full)) return i18n.t(full, { ...(st.statusParams ?? {}) }) as string;
  // Unknown tool (e.g. a new one without translation): generic text with its name.
  return i18n.t("chat.step.status.generic", { tool: m.toolName ?? "" }) as string;
}

/** Result summary of a finished step ("" when there is none). */
export function stepSummaryText(m: Message): string {
  const st = m.step;
  if (!st) return "";
  if (st.ok === false) return stepErrorText(m);
  if (st.outcome === "partial") return i18n.t("chat.step.outcome.partial") as string;
  if (st.outcome === "not_executed") {
    return st.outcomeReason
      ? (i18n.t("chat.step.outcome.notExecutedReason", { reason: reasonText(st.outcomeReason) }) as string)
      : (i18n.t("chat.step.outcome.notExecuted") as string);
  }
  return lookup("chat.step.summary", st.summaryKey, st.summaryParams, st.summaryText ?? "");
}

/** PROJ-163: the step ran but Home Assistant did not (completely) execute the command. */
export function stepWarn(m: Message): boolean {
  return m.step?.ok !== false && (m.step?.outcome === "not_executed" || m.step?.outcome === "partial");
}

function reasonText(reason: string): string {
  const key = `chat.step.reason.${reason}`;
  return i18n.exists(key) ? (i18n.t(key) as string) : (i18n.t("chat.step.reason.unknown") as string);
}

/** One line per sub-command: "<command>: <result>" (command and device names stay as sent, EC-6). */
export function stepPartLines(m: Message): string[] {
  const parts = m.step?.outcomeParts ?? [];
  return parts.map((p) => {
    const key = `chat.step.part.${p.status}`;
    const result = i18n.exists(key)
      ? (i18n.t(key, { devices: p.devices ?? "" }) as string)
      : (i18n.t("chat.step.part.unknown") as string);
    const dev = p.devices && p.status !== "partial" ? ` (${p.devices})` : "";
    return p.command ? `${p.command}: ${result}${dev}` : `${result}${dev}`;
  });
}

export function stepErrorText(m: Message): string {
  const st = m.step;
  if (!st) return "";
  const detail = typeof st.errorParams?.detail === "string" ? st.errorParams.detail : "";
  const base = i18n.t("chat.step.error.generic") as string;
  const generic = detail ? `${base}: ${detail}` : base;
  if (st.origin === "ha_fast" || st.errorKey === null || st.errorKey === undefined) {
    return st.ok === false ? generic : "";
  }
  return lookup("chat.step.error", st.errorKey, st.errorParams, generic);
}

/** The line shown in the compact row. */
export function stepLabel(m: Message): string {
  const status = stepStatusText(m);
  if (m.toolStatus === "done" || m.toolStatus === "error") {
    const summary = stepSummaryText(m);
    if (summary) return summary;
    // No summary known (e.g. a tool without one): keep the status text as before.
    return status || m.content;
  }
  return status || m.content;
}

/** "1,3 s" / "1.3 s" — number format of the active language. */
export function formatDuration(ms: number | undefined): string {
  if (ms === undefined || !Number.isFinite(ms)) return "";
  const secs = ms / 1000;
  const fmt = new Intl.NumberFormat(intlLocale(i18n.language), {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  return i18n.t("chat.step.seconds", { value: fmt.format(secs) }) as string;
}

/** Name of the tool in readable form. */
export function toolDisplayName(m: Message): string {
  const name = m.toolName ?? "";
  if (m.step?.origin === "mcp") return name;
  const key = `chat.step.tool.${name}`;
  return i18n.exists(key) ? (i18n.t(key) as string) : name;
}

/** Field name of an argument: translated for own tools, unchanged for MCP tools (AK-5, AK-6). */
export function argLabel(m: Message, field: string): string {
  if (m.step?.origin === "mcp") return field;
  const key = `chat.step.args.${field}`;
  return i18n.exists(key) ? (i18n.t(key) as string) : field;
}

/** Argument value as plain text; lists comma-separated; credentials as "hidden". */
export function argScalar(value: unknown): string {
  if (value === HIDDEN_VALUE) return i18n.t("chat.step.hidden") as string;
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  return String(value);
}

export function isPlainObject(v: unknown): v is Record<string, unknown> {
  return !!v && typeof v === "object" && !Array.isArray(v);
}

// ---------- Groups ----------

export interface TurnStepSummary {
  count: number;
  totalMs: number;
  hasError: boolean;
  hasWarning: boolean;
  hasCloud: boolean;
}

export function summarizeSteps(steps: Message[]): TurnStepSummary {
  let first: number | undefined;
  let last: number | undefined;
  let sum = 0;
  for (const m of steps) {
    const s = m.step;
    if (s?.startedAt !== undefined) {
      first = first === undefined ? s.startedAt : Math.min(first, s.startedAt);
      const end = s.endedAt ?? (s.durationMs !== undefined ? s.startedAt + s.durationMs : undefined);
      if (end !== undefined) last = last === undefined ? end : Math.max(last, end);
    }
    sum += s?.durationMs ?? 0;
  }
  const span = first !== undefined && last !== undefined ? last - first : sum;
  return {
    count: steps.length,
    totalMs: Math.max(0, span),
    hasError: steps.some((m) => m.toolStatus === "error"),
    hasWarning: steps.some((m) => stepWarn(m)),
    hasCloud: steps.some((m) => m.step?.cloud === true),
  };
}

/** A successful cloud step in the request → hint below the answer (AK-22, AK-23). */
export function turnUsedCloud(steps: Message[]): boolean {
  return steps.some((m) => m.step?.cloud === true && m.toolStatus === "done");
}

export function cloudProvider(m: Message): string | undefined {
  return m.step?.provider;
}
