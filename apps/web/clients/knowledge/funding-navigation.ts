import { apiJson } from "../backend/http";

export interface NavigationItem {
  id: number;
  label: string;
  kind?: string | null;
  hasChildren: boolean;
  partial: boolean;
  references: { kind: string; targetId: string }[];
}

export function getNavigation(parentId: number | undefined, signal: AbortSignal) {
  const query = parentId === undefined ? "" : `?parent_id=${parentId}`;
  return apiJson<{ items: NavigationItem[] }>(`/knowledge/funding/navigation${query}`, { signal });
}

export function getFundingEntity(targetId: string, signal: AbortSignal) {
  return apiJson<{ name: string; programCategory: string | null; navigationCategories: string[] }>(
    `/knowledge/funding/entity?${new URLSearchParams({ target_id: targetId })}`, { signal },
  );
}


export function getFundingExamples(sourceId: number, signal: AbortSignal) {
  return apiJson<{ items: { id: number; label: string; nodeIds: number[]; categoryLabels: string[] }[] }>(
    `/knowledge/funding/examples?source_id=${sourceId}`, { signal },
  );
}
