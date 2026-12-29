import { STREAM_API_URL } from "./api";
import { fetchWithAuth } from "./fetchWithAuth";

// Admin dashboard data sources (PROJ-77) — Weaviate schema overview, served by
// alice-agent's /admin/weaviate/schemas endpoint.

export interface WeaviateSchema {
  name: string;
  count: number;
}

export async function fetchWeaviateSchemas(): Promise<WeaviateSchema[]> {
  if (!STREAM_API_URL) throw new Error("STREAM_API_URL nicht konfiguriert");
  let res: Response;
  try {
    res = await fetchWithAuth(`${STREAM_API_URL}/admin/weaviate/schemas`, {
      method: "GET",
    });
  } catch {
    throw new Error("Netzwerkfehler -- Weaviate-Schemas konnten nicht geladen werden.");
  }
  if (!res.ok) throw new Error(`Serverfehler (${res.status})`);
  const data = await res.json();
  return data.schemas ?? [];
}
