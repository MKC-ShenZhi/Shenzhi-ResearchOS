/** Message-local Markdown projection. Slots are generated here, never read from model HTML. */
import { isMarkdownBlock, type ContentBlock } from "../../../clients/backend/agent-message";

export interface MessageDocument {
  markdown: string;
  content: string;
  slots: Array<{ token: string; offset: number; block: ContentBlock }>;
}

export function messageDocument(blocks: readonly ContentBlock[], nonce = globalThis.crypto.randomUUID()): MessageDocument {
  const markdown = blocks.filter(isMarkdownBlock).map((block) => block.content).join("");
  // A model-authored lookalike, even split across MarkdownBlocks, cannot claim a slot.
  let prefix = `\uE000shenzhi-slot-${nonce}-`;
  while (markdown.includes(prefix)) prefix += "x";
  let content = "", offset = 0;
  const slots: MessageDocument["slots"] = [];
  for (const block of blocks) {
    if (isMarkdownBlock(block)) {
      content += block.content;
      offset += block.content.length;
    } else {
      const token = `${prefix}${slots.length}\uE001`;
      slots.push({ token, offset, block });
      content += token;
    }
  }
  return { markdown, content, slots };
}

/** Streamdown normally parses display chunks separately while streaming. */
export function continuousMessageMarkdown(content: string): string[] {
  return [content];
}

interface HtmlNode {
  type: string;
  tagName?: string;
  value?: string;
  properties?: Record<string, unknown>;
  children?: HtmlNode[];
  [key: string]: unknown;
}

export const MESSAGE_BLOCK_TAG = "shenzhi-message-block";
const flowContainers = new Set(["div", "li", "blockquote", "td", "th", "section", "article", "aside", "figure", "figcaption"]);
const isSlot = (node: HtmlNode) => node.type === "element" && node.tagName === MESSAGE_BLOCK_TAG;

/** Run AFTER sanitization/hardening. Only exact generated tokens create controlled elements. */
export function rehypeMessageBlocks({ tokens }: { tokens: readonly string[] }) {
  function textNodes(value: string): HtmlNode[] {
    const output: HtmlNode[] = [];
    let cursor = 0;
    while (cursor < value.length) {
      let next = -1, slot = -1;
      for (let index = 0; index < tokens.length; index++) {
        const found = value.indexOf(tokens[index], cursor);
        if (found >= 0 && (next < 0 || found < next)) { next = found; slot = index; }
      }
      if (slot < 0) { output.push({ type: "text", value: value.slice(cursor) }); break; }
      if (next > cursor) output.push({ type: "text", value: value.slice(cursor, next) });
      output.push({ type: "element", tagName: MESSAGE_BLOCK_TAG, properties: { dataMessageSlot: slot }, children: [] });
      cursor = next + tokens[slot].length;
    }
    return output;
  }

  function visit(node: HtmlNode): HtmlNode[] {
    if (node.type === "text") return textNodes(node.value ?? "");
    if (!node.children) return [node];
    const children = node.children.flatMap(visit);
    if (node.type === "root" || flowContainers.has(node.tagName ?? "") || !children.some(isSlot)) {
      node.children = children;
      return [node];
    }
    // Lift flow cards out of p/a/strong/code/pre/etc. to keep the resulting DOM valid,
    // while leaving list items and blockquotes intact. Actual code text is preserved.
    const output: HtmlNode[] = [];
    let segment: HtmlNode[] = [];
    const flush = () => {
      if (segment.length) output.push({ ...node, children: segment });
      segment = [];
    };
    for (const child of children) {
      if (isSlot(child)) { flush(); output.push(child); }
      else segment.push(child);
    }
    flush();
    return output;
  }
  return (tree: HtmlNode) => { visit(tree); };
}
