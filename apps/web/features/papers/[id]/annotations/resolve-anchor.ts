import type { AnnotationItem, AnnotationRect } from "@/clients/backend/paper-annotations";
import { normalizeSelectionRects } from "./anchor";

type TextPosition = { node: Text; start: number; endNode: Text; end: number };

function normalizedTextLayer(layer: HTMLElement): { text: string; positions: TextPosition[] } {
  const walker = document.createTreeWalker(layer, NodeFilter.SHOW_TEXT);
  let text = "";
  const positions: TextPosition[] = [];
  let pendingWhitespace: TextPosition | null = null;
  let node: Node | null;
  while ((node = walker.nextNode())) {
    const current = node as Text;
    const value = current.data;
    for (let offset = 0; offset < value.length; offset += 1) {
      const position = { node: current, start: offset, endNode: current, end: offset + 1 };
      if (/\s/u.test(value[offset])) {
        if (text && !pendingWhitespace) pendingWhitespace = position;
        else if (pendingWhitespace) { pendingWhitespace.endNode = current; pendingWhitespace.end = offset + 1; }
        continue;
      }
      if (pendingWhitespace) {
        text += " ";
        positions.push(pendingWhitespace);
        pendingWhitespace = null;
      }
      text += value[offset];
      positions.push(position);
    }
  }
  return { text, positions };
}

function normalizeText(value: string) { return value.replace(/\s+/gu, " ").trim(); }

/** Recover only a unique whitespace-normalized occurrence on the recorded page; never persist it. */
export function resolveAnchorInTextLayer(item: AnnotationItem, layer: HTMLElement, frame: HTMLElement): AnnotationRect[] | null {
  const normalized = normalizedTextLayer(layer);
  const text = normalized.text;
  const selected = normalizeText(item.selected_text);
  if (!selected) return null;
  const candidates: number[] = [];
  let offset = 0;
  while (offset < text.length) {
    const found = text.indexOf(selected, offset);
    if (found < 0) break;
    const prefix = normalizeText(item.anchor.prefix);
    const suffix = normalizeText(item.anchor.suffix);
    const actualPrefix = text.slice(0, found).slice(-prefix.length);
    const actualSuffix = text.slice(found + selected.length).slice(0, suffix.length);
    if ((!prefix || actualPrefix === prefix) && (!suffix || actualSuffix === suffix)) candidates.push(found);
    offset = found + 1;
  }
  if (candidates.length !== 1) return null;
  const start = candidates[0];
  const end = start + selected.length;
  const first = normalized.positions[start];
  const last = normalized.positions[end - 1];
  if (!first || !last) return null;
  const range = document.createRange();
  range.setStart(first.node, first.start);
  range.setEnd(last.endNode, last.end);
  const rects = normalizeSelectionRects(Array.from(range.getClientRects()), frame.getBoundingClientRect());
  return rects.length ? rects : null;
}
