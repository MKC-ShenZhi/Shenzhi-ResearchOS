import { apiJson } from "../backend/http";

export type Topic = {
  id: string;
  category?: string;
  level?: string;
  nodeKind?: string;
  branch?: string;
  depth?: number;
  parentId?: string | null;
  parentIds?: string[];
  nameZh?: string;
  nameEn?: string;
  imagePath?: string | null;
  descriptionZh?: string | null;
  descriptionEn?: string | null;
  enabled?: boolean;
  matchingEnabled?: boolean;
  paperCount?: number | null;
  sourceId?: string | null;
  sources?: unknown[];
};
export type Branch = Topic & { occurrenceId: string; children?: Branch[] };
export const curated = {
  tree: (signal?: AbortSignal) => apiJson<{tree: Branch[]}>("/knowledge/curated-topics/tree", {signal}),
};
