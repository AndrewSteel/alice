import { fetchWithAuth } from "./fetchWithAuth";

const DMS_FOLDERS_ENDPOINT = "/api/dms/folders";

// ---------- Types ----------

export interface DmsFolder {
  id: number;
  path: string;
  description: string | null;
  enabled: boolean;
  created_at: string;
  updated_at: string;
}

export interface CreateFolderInput {
  path: string;
  description?: string | null;
}

export interface UpdateFolderInput {
  path?: string;
  description?: string | null;
  enabled?: boolean;
}

export type ConflictType = "exact" | "ancestor" | "descendant" | null;

export interface BrowseEntry {
  name: string;
  path: string;
  conflictType: ConflictType;
}

export interface BrowseResult {
  path: string;
  conflictType: ConflictType;
  entries: BrowseEntry[];
}

/**
 * Error with a machine-readable code instead of a display text. The API sends
 * `{"error": "<code>"}`; "network" (no response) and "generic" (anything else)
 * are added here. The UI translates the code (see Settings/dms-errors.ts).
 */
export class DmsApiError extends Error {
  readonly code: string;

  constructor(code: string) {
    super(code);
    this.name = "DmsApiError";
    this.code = code;
  }
}

// ---------- Helpers ----------

/** Same order as the API: per path segment, case-insensitive (a, a/x, a-b). */
export function sortFolders(folders: DmsFolder[]): DmsFolder[] {
  const key = (p: string) => p.toLowerCase().split("/");
  return [...folders].sort((a, b) => {
    const ka = key(a.path);
    const kb = key(b.path);
    for (let i = 0; i < Math.min(ka.length, kb.length); i++) {
      if (ka[i] !== kb[i]) return ka[i] < kb[i] ? -1 : 1;
    }
    return ka.length - kb.length || a.id - b.id;
  });
}

async function request(url: string, init: RequestInit): Promise<Response> {
  let res: Response;
  try {
    res = await fetchWithAuth(url, init);
  } catch {
    throw new DmsApiError("network");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new DmsApiError(typeof body?.error === "string" ? body.error : "generic");
  }
  return res;
}

// ---------- API Functions ----------

/** Fetches all DMS watched folders (sorted by path). */
export async function getFolders(): Promise<DmsFolder[]> {
  const res = await request(DMS_FOLDERS_ENDPOINT, { method: "GET" });
  const body = await res.json();
  return Array.isArray(body?.folders) ? sortFolders(body.folders) : [];
}

/** Creates a new DMS watched folder. */
export async function createFolder(data: CreateFolderInput): Promise<DmsFolder> {
  const res = await request(DMS_FOLDERS_ENDPOINT, {
    method: "POST",
    body: JSON.stringify(data),
  });
  return res.json();
}

/** Updates an existing DMS watched folder (partial update). */
export async function updateFolder(
  id: number,
  data: UpdateFolderInput
): Promise<DmsFolder> {
  const res = await request(DMS_FOLDERS_ENDPOINT, {
    method: "PUT",
    body: JSON.stringify({ id, ...data }),
  });
  return res.json();
}

/**
 * Lists the direct subdirectories of a NAS path (defaults to the /mnt/nas
 * mount point), annotated with conflict status against active DMS folders.
 * `excludeFolderId` excludes a folder (e.g. the one currently being edited)
 * from conflict marking.
 */
export async function browseFolders(
  path?: string,
  excludeFolderId?: number
): Promise<BrowseResult> {
  const params = new URLSearchParams();
  if (path) params.set("path", path);
  if (excludeFolderId != null) params.set("excludeFolderId", String(excludeFolderId));
  const qs = params.toString();
  const res = await request(`${DMS_FOLDERS_ENDPOINT}/browse${qs ? `?${qs}` : ""}`, {
    method: "GET",
  });
  const body = await res.json();
  if (body && Array.isArray(body.entries)) return body;
  return { path: path ?? "/mnt/nas", conflictType: null, entries: [] };
}

/** Removes a folder from the monitoring (files on the NAS stay untouched). */
export async function deleteFolder(id: number): Promise<void> {
  await request(`${DMS_FOLDERS_ENDPOINT}?id=${encodeURIComponent(id)}`, {
    method: "DELETE",
  });
}
