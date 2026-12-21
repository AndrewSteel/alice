import { clearToken, getToken } from "./auth";
import { fetchWithAuth } from "./fetchWithAuth";

const CHAT_ENDPOINT = "/api/webhook/v1/chat/completions";
const SESSIONS_ENDPOINT = "/api/webhook/alice/sessions";

/**
 * Streaming endpoint base URL. When undefined, the chat falls back to
 * the legacy non-streaming `sendMessage()` path (PROJ-31 backwards compat).
 */
export const STREAM_API_URL: string | undefined =
  process.env.NEXT_PUBLIC_STREAM_API_URL;

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface SessionResponse {
  session_id: string;
  title: string | null;
  started_at: string;
  last_activity: string;
}

export interface MessageResponse {
  role: string;
  content: string;
  timestamp: string;
  msg_type?: string;
  /** PROJ-135: stored agent steps (only entries with details). */
  steps?: Array<Record<string, unknown>> | null;
}

// ---------- Session API ----------

/**
 * Fetches all sessions for the authenticated user.
 */
export async function fetchSessions(): Promise<SessionResponse[]> {
  let res: Response;
  try {
    res = await fetchWithAuth(SESSIONS_ENDPOINT, {
      method: "GET",
    });
  } catch {
    throw new Error("Netzwerkfehler -- Sessions konnten nicht geladen werden.");
  }

  if (!res.ok) {
    throw new Error(`Serverfehler (${res.status}) beim Laden der Sessions.`);
  }

  const data = await res.json();

  // The API returns { sessions: [...] } — extract the array
  if (Array.isArray(data)) {
    return data;
  }
  if (data && Array.isArray(data.sessions)) {
    return data.sessions;
  }

  return [];
}

/**
 * Fetches all messages for a given session.
 */
export async function fetchSessionMessages(
  sessionId: string
): Promise<MessageResponse[]> {
  let res: Response;
  try {
    res = await fetchWithAuth(`${SESSIONS_ENDPOINT}/messages?session_id=${encodeURIComponent(sessionId)}`, {
      method: "GET",
    });
  } catch {
    throw new Error("Netzwerkfehler -- Nachrichten konnten nicht geladen werden.");
  }

  if (res.status === 403) {
    throw new Error("Kein Zugriff auf diese Session.");
  }

  if (!res.ok) {
    throw new Error(`Serverfehler (${res.status}) beim Laden der Nachrichten.`);
  }

  const data = await res.json();

  // The API may return { messages: [...] } or a plain array
  if (Array.isArray(data)) {
    return data;
  }
  if (data && Array.isArray(data.messages)) {
    return data.messages;
  }

  return [];
}

/**
 * Renames a session on the backend.
 */
export async function renameSessionApi(
  sessionId: string,
  title: string
): Promise<void> {
  let res: Response;
  try {
    res = await fetchWithAuth(SESSIONS_ENDPOINT, {
      method: "PATCH",
      body: JSON.stringify({ session_id: sessionId, title }),
    });
  } catch {
    throw new Error("Netzwerkfehler -- Umbenennen fehlgeschlagen.");
  }

  if (res.status === 403) {
    throw new Error("Kein Zugriff auf diese Session.");
  }

  if (!res.ok) {
    throw new Error(`Serverfehler (${res.status}) beim Umbenennen.`);
  }
}

/**
 * Deletes a session on the backend.
 */
export async function deleteSessionApi(sessionId: string): Promise<void> {
  let res: Response;
  try {
    res = await fetchWithAuth(`${SESSIONS_ENDPOINT}?session_id=${encodeURIComponent(sessionId)}`, {
      method: "DELETE",
    });
  } catch {
    throw new Error("Netzwerkfehler -- Loeschen fehlgeschlagen.");
  }

  if (res.status === 403) {
    throw new Error("Kein Zugriff auf diese Session.");
  }

  if (!res.ok) {
    throw new Error(`Serverfehler (${res.status}) beim Loeschen.`);
  }
}

// ---------- Admin API (PROJ-52) ----------

export interface AdminSessionItem {
  session_id: string;
  username: string;
  started_at: string;
  last_activity: string;
  session_type: string | null;
  title: string | null;
  source: string | null;
  message_count: number;
}

export interface AdminMessageItem {
  id: number;
  role: string;
  content: string;
  msg_type: string | null;
  timestamp: string;
}

export interface AdminSessionsResponse {
  sessions: AdminSessionItem[];
  total: number;
  page: number;
  limit: number;
}

export async function fetchAdminSessions(
  page: number = 1,
  limit: number = 20
): Promise<AdminSessionsResponse> {
  if (!STREAM_API_URL) throw new Error("STREAM_API_URL nicht konfiguriert");
  let res: Response;
  try {
    res = await fetchWithAuth(
      `${STREAM_API_URL}/admin/sessions?page=${page}&limit=${limit}`,
      { method: "GET" }
    );
  } catch {
    throw new Error("Netzwerkfehler beim Laden des Archivs.");
  }
  if (!res.ok) throw new Error(`Serverfehler (${res.status})`);
  return res.json();
}

export async function fetchAdminSessionMessages(
  sessionId: string
): Promise<{ session: AdminSessionItem; messages: AdminMessageItem[] }> {
  if (!STREAM_API_URL) throw new Error("STREAM_API_URL nicht konfiguriert");
  let res: Response;
  try {
    res = await fetchWithAuth(
      `${STREAM_API_URL}/admin/sessions/${encodeURIComponent(sessionId)}`,
      { method: "GET" }
    );
  } catch {
    throw new Error("Netzwerkfehler beim Laden der Session.");
  }
  if (res.status === 404) throw new Error("404: Session nicht gefunden");
  if (!res.ok) throw new Error(`Serverfehler (${res.status})`);
  return res.json();
}

export async function deleteAdminSession(sessionId: string): Promise<void> {
  if (!STREAM_API_URL) throw new Error("STREAM_API_URL nicht konfiguriert");
  let res: Response;
  try {
    res = await fetchWithAuth(
      `${STREAM_API_URL}/admin/sessions/${encodeURIComponent(sessionId)}`,
      { method: "DELETE" }
    );
  } catch {
    throw new Error("Netzwerkfehler beim Löschen.");
  }
  if (res.status === 404) throw new Error("404: Session nicht gefunden");
  if (!res.ok) throw new Error(`Serverfehler (${res.status})`);
}

export interface ChatCompletionResponse {
  id: string;
  object: string;
  created: number;
  model: string;
  choices: {
    index: number;
    message: { role: string; content: string };
    finish_reason: string;
  }[];
  usage: {
    prompt_tokens: number;
    completion_tokens: number;
    total_tokens: number;
  };
}

/**
 * Sends a chat message to the Alice backend.
 * Automatically attaches the JWT Bearer token.
 * On 401, clears the token and redirects to /login.
 */
export async function sendMessage(
  messages: ChatMessage[],
  sessionId: string
): Promise<string> {
  let res: Response;
  try {
    res = await fetchWithAuth(CHAT_ENDPOINT, {
      method: "POST",
      body: JSON.stringify({
        messages,
        session_id: sessionId,
      }),
    });
  } catch {
    throw new Error(
      "Netzwerkfehler -- bitte pruefe deine Verbindung und versuche es erneut."
    );
  }

  if (res.status === 429) {
    throw new Error("Zu viele Anfragen -- bitte kurz warten.");
  }

  if (!res.ok) {
    throw new Error(
      `Serverfehler (${res.status}) -- bitte versuche es erneut.`
    );
  }

  let data: ChatCompletionResponse;
  try {
    data = await res.json();
  } catch {
    throw new Error("Ungueltige Antwort vom Server -- bitte versuche es erneut.");
  }

  const assistantMessage = data.choices?.[0]?.message?.content;
  if (!assistantMessage) {
    throw new Error("Keine Antwort von Alice erhalten.");
  }

  return assistantMessage;
}

// ---------- Streaming Chat (PROJ-31) ----------

// PROJ-54: vision result item shape from alice-agent (PROJ-128: source_id)
export interface VisionResult {
  /** Legacy Weaviate UUID of results from before PROJ-128 (thumbnail via the old route). */
  uuid?: string;
  /** Source id (PROJ-128): key of the card and of the thumbnail. */
  source_id?: string;
  kind?: "document" | "email" | "image";
  /** Page / slide / sheet of the best passage (documents). */
  page?: string | null;
  page_type?: "Seite" | "Folie" | "Blatt" | string | null;
  document_type: string;
  filename: string;
  metadata: Record<string, unknown>;
  summary: string | null;
}

/** Key of a card: the source id, for results of older conversations the Weaviate UUID. */
export function visionKey(r: VisionResult): string {
  return r.source_id ?? r.uuid ?? "";
}

/** PROJ-135: additive fields of tool_start / tool_end. */
export interface ToolStartInfo {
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

export interface OutcomePart {
  command: string;
  status: string;
  devices?: string;
}

export interface ToolEndInfo {
  id?: string;
  outcome?: "not_executed" | "partial";
  outcomeReason?: string;
  outcomeParts?: OutcomePart[];
  ok?: boolean;
  durationMs?: number;
  summaryKey?: string | null;
  summaryParams?: Record<string, unknown>;
  errorKey?: string | null;
  errorParams?: Record<string, unknown>;
}

export interface StreamCallbacks {
  onToken: (text: string) => void;
  /** PROJ-37: reasoning-token chunk emitted before the answer text. */
  onThinking: (text: string) => void;
  onToolStart: (tool: string, status?: string, info?: ToolStartInfo) => void;
  /** PROJ-37: tool_end now carries an optional German outcome summary. */
  onToolEnd: (tool: string, summary?: string, info?: ToolEndInfo) => void;
  /** PROJ-54: structured document results for flip-card display. */
  onVisionResults?: (results: VisionResult[]) => void;
  /** PROJ-132: ids of the wiki pages a wiki tool delivered (links to them may appear in the answer). */
  onWikiPages?: (ids: string[]) => void;
  /** PROJ-85: one or more timers were just created; each carries its absolute expiry. */
  onTimerCreated?: (created: Array<{ id: string; name: string; expires_at: string }>) => void;
  /** PROJ-156: the request waits behind another chat request (sent once per request). */
  onQueueWait?: () => void;
  onDone: () => void;
  /** `code` (PROJ-156): machine-readable cause, e.g. "llm_stalled" (LLM round without progress). */
  onError: (message: string, code?: string) => void;
}

export interface StreamHandle {
  abort: () => void;
}

interface SseEvent {
  type:
    | "token"
    | "thinking"
    | "tool_start"
    | "tool_end"
    | "vision_results"
    | "wiki_pages"
    | "timer"
    | "queue_wait"
    | "done"
    | "error";
  content?: string;
  code?: string;
  tool?: string;
  status?: string;
  summary?: string;
  id?: string;
  ok?: boolean;
  origin?: "own" | "mcp" | "ha_fast";
  args?: Record<string, unknown>;
  args_raw?: string;
  status_key?: string | null;
  status_params?: Record<string, unknown>;
  summary_key?: string | null;
  summary_params?: Record<string, unknown>;
  error_key?: string | null;
  error_params?: Record<string, unknown>;
  outcome?: "not_executed" | "partial";
  outcome_reason?: string;
  outcome_parts?: OutcomePart[];
  duration_ms?: number;
  started_at?: number;
  cloud?: boolean;
  provider?: string;
  message?: string;
  results?: VisionResult[];
  ids?: string[];
  created?: Array<{ id: string; name: string; expires_at: string }>;
}

/**
 * Opens an SSE stream to the alice-agent backend.
 *
 * Uses fetch() + ReadableStream instead of EventSource because EventSource
 * does not support custom HTTP headers (we need Authorization: Bearer ...).
 *
 * Returns an abort handle that the caller can use to close the stream
 * (e.g. when the user clicks "Stopp").
 */
export function streamChat(
  sessionId: string,
  content: string,
  callbacks: StreamCallbacks,
  source?: string,
): StreamHandle {
  const token = getToken();
  if (!token) {
    window.location.href = "/login";
    return { abort: () => {} };
  }

  if (!STREAM_API_URL) {
    callbacks.onError(
      "Streaming-Endpunkt nicht konfiguriert (NEXT_PUBLIC_STREAM_API_URL fehlt)."
    );
    return { abort: () => {} };
  }

  const controller = new AbortController();
  let aborted = false;

  const abort = () => {
    if (aborted) return;
    aborted = true;
    controller.abort();
  };

  (async () => {
    let res: Response;
    try {
      // Wrapper builds the auth headers; the stream keeps its own 401/429
      // handling below (suppressAuthRedirect) since it uses callbacks, not throws.
      res = await fetchWithAuth(
        `${STREAM_API_URL}/stream/chat`,
        {
          method: "POST",
          headers: { Accept: "text/event-stream" },
          body: JSON.stringify({ session_id: sessionId, content, ...(source ? { source } : {}) }),
          signal: controller.signal,
        },
        { suppressAuthRedirect: true }
      );
    } catch (err) {
      if (aborted || (err as Error)?.name === "AbortError") return;
      callbacks.onError(
        "Verbindung unterbrochen. Bitte erneut versuchen."
      );
      return;
    }

    if (res.status === 401) {
      clearToken();
      window.location.href = "/login";
      return;
    }
    if (res.status === 429) {
      callbacks.onError("Zu viele Anfragen -- bitte kurz warten.");
      return;
    }
    if (!res.ok || !res.body) {
      callbacks.onError(
        `Serverfehler (${res.status}) -- bitte versuche es erneut.`
      );
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buffer = "";
    let done = false;

    try {
      while (!done && !aborted) {
        const { value, done: streamDone } = await reader.read();
        if (streamDone) break;
        buffer += decoder.decode(value, { stream: true });

        // SSE events are separated by a blank line ("\n\n").
        let separatorIdx: number;
        while ((separatorIdx = buffer.indexOf("\n\n")) !== -1) {
          const rawEvent = buffer.slice(0, separatorIdx);
          buffer = buffer.slice(separatorIdx + 2);

          // An event can have multiple "data:" lines -- concatenate them.
          const dataLines: string[] = [];
          for (const line of rawEvent.split("\n")) {
            if (line.startsWith("data:")) {
              dataLines.push(line.slice(5).trimStart());
            }
          }
          if (dataLines.length === 0) continue;
          const payload = dataLines.join("\n");

          if (payload === "[DONE]") {
            done = true;
            break;
          }

          let evt: SseEvent;
          try {
            evt = JSON.parse(payload);
          } catch {
            continue;
          }

          switch (evt.type) {
            case "token":
              if (typeof evt.content === "string" && evt.content.length > 0) {
                callbacks.onToken(evt.content);
              }
              break;
            case "thinking":
              if (typeof evt.content === "string") {
                callbacks.onThinking(evt.content);
              }
              break;
            case "tool_start":
              if (evt.tool) {
                callbacks.onToolStart(evt.tool, evt.status, {
                  id: evt.id,
                  origin: evt.origin,
                  args: evt.args,
                  argsRaw: evt.args_raw,
                  statusKey: evt.status_key,
                  statusParams: evt.status_params,
                  cloud: evt.cloud === true,
                  provider: evt.provider,
                  startedAt: evt.started_at,
                });
              }
              break;
            case "tool_end":
              if (evt.tool) {
                callbacks.onToolEnd(evt.tool, evt.summary, {
                  id: evt.id,
                  ok: evt.ok,
                  durationMs: evt.duration_ms,
                  summaryKey: evt.summary_key,
                  summaryParams: evt.summary_params,
                  errorKey: evt.error_key,
                  errorParams: evt.error_params,
                  outcome: evt.outcome,
                  outcomeReason: evt.outcome_reason,
                  outcomeParts: evt.outcome_parts,
                });
              }
              break;
            case "vision_results":
              if (Array.isArray(evt.results) && evt.results.length > 0) {
                callbacks.onVisionResults?.(evt.results);
              }
              break;
            case "wiki_pages":
              if (Array.isArray(evt.ids) && evt.ids.length > 0) {
                callbacks.onWikiPages?.(evt.ids);
              }
              break;
            case "timer":
              if (Array.isArray(evt.created) && evt.created.length > 0) {
                callbacks.onTimerCreated?.(evt.created);
              }
              break;
            case "queue_wait":
              callbacks.onQueueWait?.();
              break;
            case "error":
              callbacks.onError(
                evt.message || "Unbekannter Fehler vom Server.",
                evt.code
              );
              done = true;
              break;
            case "done":
              done = true;
              break;
          }
        }
      }
    } catch (err) {
      if (!aborted && (err as Error)?.name !== "AbortError") {
        callbacks.onError(
          "Verbindung unterbrochen. Bitte erneut versuchen."
        );
        return;
      }
    } finally {
      try {
        reader.releaseLock();
      } catch {
        // ignore
      }
    }

    if (!aborted) {
      callbacks.onDone();
    }
  })();

  return { abort };
}
