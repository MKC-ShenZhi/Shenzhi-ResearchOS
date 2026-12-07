import type { AnnotationAnchor, AnnotationRect } from "@/clients/backend/paper-annotations";

export type Rect = { left: number; top: number; width: number; height: number };

export type PdfToolbarPosition = { left: number; top: number };

export function getSelectionToolbarPosition(
  selectionRect: AnnotationRect,
  pageRect: Rect,
  toolbarSize: { width: number; height: number },
  viewport: { width: number; height: number },
): PdfToolbarPosition | null {
  const values = [
    selectionRect.x, selectionRect.y, selectionRect.width, selectionRect.height,
    pageRect.left, pageRect.top, pageRect.width, pageRect.height,
    toolbarSize.width, toolbarSize.height, viewport.width, viewport.height,
  ];
  if (!values.every(Number.isFinite) || pageRect.width <= 0 || pageRect.height <= 0 || toolbarSize.width <= 0 || toolbarSize.height <= 0) return null;

  const gap = 8;
  const selectionLeft = pageRect.left + selectionRect.x * pageRect.width;
  const selectionTop = pageRect.top + selectionRect.y * pageRect.height;
  const selectionBottom = pageRect.top + (selectionRect.y + selectionRect.height) * pageRect.height;
  const maxLeft = Math.max(gap, viewport.width - toolbarSize.width - gap);
  const maxTop = Math.max(gap, viewport.height - toolbarSize.height - gap);
  const left = Math.max(gap, Math.min(maxLeft, selectionLeft));
  const preferredTop = selectionTop - toolbarSize.height - gap;
  const top = Math.max(gap, Math.min(maxTop, preferredTop >= gap ? preferredTop : selectionBottom + gap));

  return { left, top };
}

export function normalizeSelectionRects(clientRects: Iterable<Rect>, pageRect: Rect): AnnotationRect[] {
  if (!(pageRect.width > 0 && pageRect.height > 0)) return [];
  const result: AnnotationRect[] = [];
  for (const rect of clientRects) {
    const left = Math.max(pageRect.left, rect.left);
    const top = Math.max(pageRect.top, rect.top);
    const right = Math.min(pageRect.left + pageRect.width, rect.left + rect.width);
    const bottom = Math.min(pageRect.top + pageRect.height, rect.top + rect.height);
    if (![left, top, right, bottom].every(Number.isFinite) || right <= left || bottom <= top) continue;
    result.push({ x: (left - pageRect.left) / pageRect.width, y: (top - pageRect.top) / pageRect.height, width: (right - left) / pageRect.width, height: (bottom - top) / pageRect.height });
  }
  return mergeSelectionRects(result);
}

export function mergeSelectionRects(rects: AnnotationRect[]): AnnotationRect[] {
  const sorted = [...rects].sort((a, b) => a.y - b.y || a.x - b.x);
  const merged: AnnotationRect[] = [];
  for (const rect of sorted) {
    const previous = merged.at(-1);
    // getClientRects() can split one selected text run into several fragments.
    // Merge only near-touching fragments on the same visual line; larger gaps
    // can represent unselected spaces, columns, or unrelated PDF text runs.
    const sameVisualLine = previous &&
      Math.abs(previous.y + previous.height / 2 - (rect.y + rect.height / 2)) <= Math.max(previous.height, rect.height) * 0.35 &&
      Math.abs(previous.height - rect.height) <= Math.max(previous.height, rect.height) * 0.35;
    const horizontalGap = previous ? rect.x - (previous.x + previous.width) : Number.POSITIVE_INFINITY;
    const adjacent = previous && horizontalGap <= Math.max(previous.height, rect.height) * 0.2;
    if (previous && sameVisualLine && adjacent) {
      previous.width = Math.max(previous.x + previous.width, rect.x + rect.width) - previous.x;
    } else merged.push({ ...rect });
  }
  return merged;
}

export function validateAnchor(anchor: AnnotationAnchor): boolean {
  return anchor.version === 1 && [0, 90, 180, 270].includes(anchor.rotation) &&
    Number.isFinite(anchor.pageWidth) && anchor.pageWidth > 0 && anchor.pageWidth <= 10_000 &&
    Number.isFinite(anchor.pageHeight) && anchor.pageHeight > 0 && anchor.pageHeight <= 10_000 &&
    anchor.rects.length > 0 && anchor.rects.length <= 100 && anchor.rects.every((rect) =>
      [rect.x, rect.y, rect.width, rect.height].every(Number.isFinite) && rect.x >= 0 && rect.y >= 0 &&
      rect.width > 0 && rect.height > 0 && rect.x + rect.width <= 1 && rect.y + rect.height <= 1);
}

export function selectionContext(pageText: string, selectedText: string, startHint = 0): { prefix: string; suffix: string } {
  const index = pageText.indexOf(selectedText, startHint);
  if (index < 0) return { prefix: "", suffix: "" };
  return { prefix: pageText.slice(Math.max(0, index - 200), index), suffix: pageText.slice(index + selectedText.length, index + selectedText.length + 200) };
}
