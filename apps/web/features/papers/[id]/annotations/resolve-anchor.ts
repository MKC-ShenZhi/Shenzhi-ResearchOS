import type { AnnotationItem, AnnotationRect } from "@/clients/backend/paper-annotations";
import { normalizeSelectionRects } from "./anchor";

/** Recover only a unique exact occurrence on the recorded page; never persist it. */
export function resolveAnchorInTextLayer(item: AnnotationItem, layer: HTMLElement, frame: HTMLElement): AnnotationRect[] | null {
  const text = layer.textContent ?? "";
  const selected = item.selected_text;
  if (!selected) return null;
  const candidates: number[] = [];
  let offset = 0;
  while (offset < text.length) {
    const found = text.indexOf(selected, offset);
    if (found < 0) break;
    const prefix = item.anchor.prefix;
    const suffix = item.anchor.suffix;
    if ((!prefix || text.slice(Math.max(0, found - prefix.length), found) === prefix) &&
        (!suffix || text.slice(found + selected.length, found + selected.length + suffix.length) === suffix)) candidates.push(found);
    offset = found + 1;
  }
  if (candidates.length !== 1) return null;
  const start = candidates[0];
  const end = start + selected.length;
  const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT);
  let node: Node | null;
  let position = 0;
  let startNode: Node | null = null;
  let endNode: Node | null = null;
  let startOffset = 0;
  let endOffset = 0;
  while ((node = walker.nextNode())) {
    const length = node.textContent?.length ?? 0;
    if (!startNode && start >= position && start < position + length) { startNode = node; startOffset = start - position; }
    if (end <= position + length) { endNode = node; endOffset = end - position; break; }
    position += length;
  }
  if (!startNode || !endNode) return null;
  const range = document.createRange();
  range.setStart(startNode, startOffset);
  range.setEnd(endNode, endOffset);
  const rects = normalizeSelectionRects(Array.from(range.getClientRects()), frame.getBoundingClientRect());
  return rects.length ? rects : null;
}
