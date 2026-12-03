import { isFileBlock, isImageBlock, isKnowledgeEntityBlock, type ContentBlock } from "../../../clients/backend/agent-message";
import type { CitationTarget } from "./citation-markers";
import { MarkdownBlock } from "./blocks/markdown-block";
import { ImageBlock } from "./blocks/image-block";
import { KnowledgeEntityBlock } from "./blocks/knowledge-entity-block";
import { FileBlock } from "./blocks/file-block";

export function BlockRenderer({ block, citations, isStreaming = false }: {
  block: ContentBlock | { id: string; type: string };
  citations: readonly CitationTarget[]; isStreaming?: boolean;
}) {
  switch (block.type) {
    case "file":
      if (isFileBlock(block)) return <FileBlock block={block} />;
      break;
    case "knowledge_entity":
      if (isKnowledgeEntityBlock(block)) return <KnowledgeEntityBlock block={block} citations={citations} />;
      break;
    case "image":
      if (isImageBlock(block)) return <ImageBlock key={block.url} block={block} citations={citations} />;
      break;
    case "markdown":
      if ("content" in block && typeof block.content === "string") {
        return <MarkdownBlock block={{ id: block.id, type: "markdown", content: block.content }}
          citations={citations} isStreaming={isStreaming} />;
      }
      break;
  }
  return <p className="my-2 text-sm text-muted">暂不支持此内容的展示。</p>;
}
