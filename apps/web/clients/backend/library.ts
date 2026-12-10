import { apiJson, expectedUserHeaders } from "./http";

export type LibrarySourceType = "platform" | "private_upload";
export type LibraryReadingStatus = "want_to_read" | "reading" | "read";

export interface LibraryFolder {
  id: number;
  name: string;
  system_key: LibraryReadingStatus | null;
  icon_key?: string | null;
  color_key?: string | null;
}

export interface LibraryItem {
  source_type: LibrarySourceType;
  source_id: string;
  title: string;
  authors: string[];
  year: number | null;
  venue: string | null;
  added_at: string;
  reading_status: LibraryReadingStatus;
  folders: LibraryFolder[];
  thumbnail_url: string | null;
  is_available: boolean;
}

export interface LibraryListResponse {
  items: LibraryItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface LibraryQuery {
  page?: number;
  page_size?: number;
  source_type?: LibrarySourceType;
  folder_id?: number;
  reading_status?: LibraryReadingStatus;
  query?: string;
  sort_by?: "added_at" | "year" | "title";
  order?: "asc" | "desc";
}

export function fetchLibraryItems(userId: string, params: LibraryQuery = {}, signal?: AbortSignal) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "") query.set(key, String(value));
  }
  const suffix = query.size ? `?${query}` : "";
  return apiJson<LibraryListResponse>(`/library/items${suffix}`, { headers: expectedUserHeaders(userId), signal });
}

export function updateLibraryFolders(userId: string, item: Pick<LibraryItem, "source_type" | "source_id">, folderIds: number[]) {
  return apiJson<{ success: boolean }>("/collections/items/folders", {
    method: "PUT", headers: expectedUserHeaders(userId),
    body: JSON.stringify({ source_type: item.source_type, source_id: item.source_id, folder_ids: folderIds }),
  });
}

export function updateLibraryReadingStatus(userId: string, item: Pick<LibraryItem, "source_type" | "source_id">, readingStatus: LibraryReadingStatus) {
  return apiJson<{ success: boolean }>("/collections/items/reading-status", {
    method: "PUT", headers: expectedUserHeaders(userId),
    body: JSON.stringify({ source_type: item.source_type, source_id: item.source_id, reading_status: readingStatus }),
  });
}
