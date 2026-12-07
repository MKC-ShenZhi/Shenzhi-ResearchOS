"use client";

import { memo, useMemo, type ReactNode } from "react";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import { defaultRehypePlugins, Streamdown, type StreamdownProps } from "streamdown";
import "katex/dist/katex.min.css";
import { cn } from "../../../lib/utils";
import { markdownElements } from "../../../components/renderers/markdown-elements";
import { normalizeMathDelimiters } from "../../../components/renderers/math-delimiters";
import { remarkCitations, type CitationTarget } from "./citation-markers";
import { ReferenceCitation } from "./reference-citation";
import { continuousMessageMarkdown, MESSAGE_BLOCK_TAG, rehypeMessageBlocks } from "./message-document";

type StreamdownRendererProps = {
  content: string;
  className?: string;
  isStreaming?: boolean;
  citations?: readonly CitationTarget[];
  messageSlots?: readonly string[];
  renderMessageBlock?: (index: number) => ReactNode;
};

const remarkPlugins: StreamdownProps["remarkPlugins"] = [remarkGfm, remarkMath];
// Sanitize model output before KaTeX generates its HTML and MathML.
const rehypePlugins: StreamdownProps["rehypePlugins"] = [
  defaultRehypePlugins.sanitize,
  defaultRehypePlugins.undoubleClobberPrefix,
  defaultRehypePlugins.harden,
  [rehypeKatex, { trust: false, strict: "ignore" }],
];
const EMPTY_CITATIONS: readonly CitationTarget[] = [];

export const StreamdownRenderer = memo(function StreamdownRenderer({
  content,
  className,
  isStreaming = false,
  citations = EMPTY_CITATIONS,
  messageSlots,
  renderMessageBlock,
}: StreamdownRendererProps) {
  const plugins = useMemo<StreamdownProps["remarkPlugins"]>(() => [
    ...remarkPlugins!, [remarkCitations, { citations, isStreaming }],
  ], [citations, isStreaming]);
  const messageRehypePlugins = useMemo<StreamdownProps["rehypePlugins"]>(() => messageSlots
    ? [...rehypePlugins.slice(0, -1), [rehypeMessageBlocks, { tokens: messageSlots }], rehypePlugins.at(-1)!]
    : rehypePlugins, [messageSlots]);
  const components = useMemo<StreamdownProps["components"]>(() => ({
    ...markdownElements,
    inlineCode: markdownElements.code,
    [MESSAGE_BLOCK_TAG]: ({ node }) => {
      const index = node?.properties.dataMessageSlot;
      return typeof index === "number" && Number.isInteger(index) && index >= 0 && index < (messageSlots?.length ?? 0)
        ? <div className="my-3 min-w-0">{renderMessageBlock?.(index)}</div> : null;
    },
    a: ({ href, children }) => {
      // rehype-sanitize prefixes fragment links to prevent DOM clobbering.
      // Resolve only our generated targets and retain sanitization for all others.
      const citation = citations.find((target) => target.href === href
        || `#user-content-${target.href.slice(1)}` === href);
      return citation ? (
        <sup className="ml-0.5 inline-flex align-super text-[10px] leading-none">
          <ReferenceCitation citation={citation} />
        </sup>
      ) : markdownElements.a({ href, children });
    },
  }), [citations, messageSlots, renderMessageBlock]);
  return (
    <Streamdown
      className={cn("min-w-0 space-y-0 break-words text-[15px] leading-7", className)}
      mode={isStreaming ? "streaming" : "static"}
      isAnimating={isStreaming}
      components={components}
      controls={false}
      skipHtml
      parseMarkdownIntoBlocksFn={messageSlots ? continuousMessageMarkdown : undefined}
      remarkPlugins={plugins}
      rehypePlugins={messageRehypePlugins}
    >
      {normalizeMathDelimiters(content)}
    </Streamdown>
  );
});
