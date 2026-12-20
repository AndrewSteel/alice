/**
 * Chat message types — single source of truth for the message-stream model.
 *
 * Every visually distinct piece of content in the chat is a `Message` with an
 * explicit `role`. Renderers dispatch on `role`; new roles only require a new
 * renderer file (no changes to existing components).
 */

export type MessageRole =
  | "user" // user input
  | "assistant" // LLM answer text (markdown, full typography)
  | "tool_call" // tool invocation: name + status text, 14px / gray
  | "thinking" // LLM intermediate text / reasoning, 14px / gray
  | "error" // error message, red style
  | "status"; // system info (connection status etc.)

export type ToolStatus = "running" | "done" | "error";

/**
 * PROJ-135: language-neutral data of one agent step. The texts are built from i18n keys at render time, so they
 * follow the current language setting (also after a reload). `statusText` / `summaryText` are the legacy texts of
 * the stream, the fallback for keys without a translation.
 */
export interface OutcomePart {
  command: string;
  status: string;
  devices?: string;
}

export interface StepDetail {
  id?: string;
  origin?: "own" | "mcp" | "ha_fast";
  args?: Record<string, unknown>;
  argsRaw?: string;
  statusKey?: string | null;
  statusParams?: Record<string, unknown>;
  statusText?: string;
  summaryKey?: string | null;
  summaryParams?: Record<string, unknown>;
  summaryText?: string;
  errorKey?: string | null;
  errorParams?: Record<string, unknown>;
  /** PROJ-163: Home Assistant command not or only partly executed (absent = as before). */
  outcome?: "not_executed" | "partial";
  outcomeReason?: string;
  outcomeParts?: OutcomePart[];
  ok?: boolean;
  durationMs?: number;
  startedAt?: number;
  endedAt?: number;
  cloud?: boolean;
  provider?: string;
  /** false for steps of sessions from before PROJ-135: nothing to expand. */
  hasDetails: boolean;
}

export interface Message {
  id: string;
  role: MessageRole;
  content: string;
  createdAt: number; // unix ms
  streaming?: boolean;

  // Only when role === "tool_call":
  toolName?: string;
  toolStatus?: ToolStatus;
  step?: StepDetail;

  // Reserved extension points (no breaking change to add more later):
  // attachments?: Attachment[]
  // metadata?: Record<string, unknown>
}
