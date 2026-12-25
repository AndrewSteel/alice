import { fetchWithAuth } from "./fetchWithAuth";

// PROJ-140: alice-mailbox-api. Errors are error codes ({"error": "<code>"}); the UI translates them
// (settings.mail.errors.<code>), this file holds no display texts.
const URL = "/api/mail/mailboxes";

// ---------- Types ----------

/** Fields every role gets. A household member gets nothing else (no host, user name, owner). */
export interface Mailbox {
  id: string;
  display_name: string;
  status: "active" | "syncing" | "error" | "unclassified";
  last_error: string | null;
  mails_indexed: number;
  last_synced_at: string | null;
  // Admin only:
  imap_host?: string;
  imap_port?: number;
  imap_username?: string;
  ssl_enabled?: boolean;
  sync_interval?: number;
  start_date?: string | null;
  owner_name?: string | null;
  created_at?: string;
}

export interface CreateMailboxInput {
  display_name: string;
  imap_host: string;
  imap_port: number;
  imap_username: string;
  password: string;
  ssl_enabled: boolean;
  sync_interval: number;
  start_date?: string | null;
}

export interface UpdateMailboxInput {
  id: string;
  display_name?: string;
  imap_host?: string;
  imap_port?: number;
  imap_username?: string;
  password?: string;
  ssl_enabled?: boolean;
  sync_interval?: number;
  start_date?: string | null;
}

/** Error with the code of the API; "network_error" if the API is unreachable, "unknown_error" if there is none. */
export class MailApiError extends Error {
  code: string;
  constructor(code: string) {
    super(code);
    this.code = code;
  }
}

// ---------- Helpers ----------

async function call(init?: RequestInit, query = ""): Promise<Response> {
  let res: Response;
  try {
    res = await fetchWithAuth(URL + query, init);
  } catch {
    throw new MailApiError("network_error");
  }
  if (!res.ok) {
    const body = (await res.json().catch(() => ({}))) as { error?: unknown };
    throw new MailApiError(typeof body.error === "string" ? body.error : "unknown_error");
  }
  return res;
}

// ---------- API ----------

export async function getMailboxes(): Promise<Mailbox[]> {
  const body = (await (await call()).json()) as { mailboxes: Mailbox[] };
  return body.mailboxes;
}

export async function createMailbox(data: CreateMailboxInput): Promise<Mailbox> {
  return (await call({ method: "POST", body: JSON.stringify(data) })).json();
}

export async function updateMailbox(data: UpdateMailboxInput): Promise<Mailbox> {
  return (await call({ method: "PUT", body: JSON.stringify(data) })).json();
}

export async function deleteMailbox(id: string): Promise<void> {
  await call({ method: "DELETE" }, `?id=${encodeURIComponent(id)}`);
}
