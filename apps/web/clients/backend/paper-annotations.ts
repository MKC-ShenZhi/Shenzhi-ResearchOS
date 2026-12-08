import { apiJson, expectedUserHeaders } from "./http";

export type AnnotationColor = "yellow" | "green" | "blue" | "pink" | "purple";
export type AnnotationKind = "highlight" | "note";
export type AnnotationRect = { x: number; y: number; width: number; height: number };
export type AnnotationAnchor = {
  version: 1;
  prefix: string;
  suffix: string;
  pageWidth: number;
  pageHeight: number;
  rotation: 0 | 90 | 180 | 270;
  rects: AnnotationRect[];
};
export type AnnotationItem = {
  id: number;
  paper_id: string;
  page_number: number;
  kind: AnnotationKind;
  selected_text: string;
  note_content: string | null;
  color: AnnotationColor;
  anchor: AnnotationAnchor;
  document_fingerprint: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};
export type AnnotationCreate = Pick<AnnotationItem, "page_number" | "kind" | "selected_text" | "note_content" | "color" | "document_fingerprint" | "anchor">;
export type AnnotationUpdate = { expected_version: number; note_content?: string | null; color?: AnnotationColor };
export type AnnotationList = { items: AnnotationItem[]; total: number; page: number; page_size: number };
export type AnnotationOverlay = { items: AnnotationItem[]; page_number: number };

const base = (paperId: string) => `/papers/${encodeURIComponent(paperId)}/annotations`;
export const paperAnnotationsQueryKey = (userId: string, paperId: string, page: number, pageSize: number, query: string, kind: string) =>
  ["paper-annotations", userId, paperId, page, pageSize, query, kind] as const;
export const paperAnnotationOverlayQueryKey = (userId: string, paperId: string, pageNumber: number) =>
  ["paper-annotation-overlay", userId, paperId, pageNumber] as const;

export function fetchPaperAnnotations(userId: string, paperId: string, options: { page: number; pageSize: number; query: string; kind: string }) {
  const search = new URLSearchParams({ page: String(options.page), page_size: String(options.pageSize), q: options.query, kind: options.kind });
  return apiJson<AnnotationList>(`${base(paperId)}?${search}`, { headers: expectedUserHeaders(userId), cache: "no-store" });
}
export function fetchPaperAnnotationOverlay(userId: string, paperId: string, pageNumber: number) {
  const search = new URLSearchParams({ page_number: String(pageNumber) });
  return apiJson<AnnotationOverlay>(`${base(paperId)}/overlay?${search}`, { headers: expectedUserHeaders(userId), cache: "no-store" });
}
export function createPaperAnnotation(userId: string, paperId: string, input: AnnotationCreate) {
  return apiJson<AnnotationItem>(base(paperId), { method: "POST", headers: expectedUserHeaders(userId), body: JSON.stringify(input), cache: "no-store" });
}
export function updatePaperAnnotation(userId: string, paperId: string, annotationId: number, input: AnnotationUpdate) {
  return apiJson<AnnotationItem>(`${base(paperId)}/${annotationId}`, { method: "PATCH", headers: expectedUserHeaders(userId), body: JSON.stringify(input), cache: "no-store" });
}
export function deletePaperAnnotation(userId: string, paperId: string, annotationId: number, expectedVersion: number) {
  const search = new URLSearchParams({ expected_version: String(expectedVersion) });
  return apiJson<void>(`${base(paperId)}/${annotationId}?${search}`, { method: "DELETE", headers: expectedUserHeaders(userId), cache: "no-store" });
}
