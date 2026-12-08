import type { KnowledgeEntityBlock as KnowledgeEntityBlockData } from "../../../../clients/backend/agent-message";
import type { CitationTarget } from "../citation-markers";
import { PaperEntityCard } from "./entities/paper-entity-card";
import { AuthorEntityCard } from "./entities/author-entity-card";
import { FundingEntityCard } from "./entities/funding-entity-card";

/** Adapt each entity's protocol here; entity cards own their presentation. */
export function KnowledgeEntityBlock({ block, citations }: {
  block: KnowledgeEntityBlockData; citations: readonly CitationTarget[];
}) {
  switch (block.entity_type) {
    case "paper":
      return <PaperEntityCard title={block.title} entityId={block.entity_id} data={block.data}
        referenceIds={block.reference_ids} citations={citations} />;
    case "author":
      return <AuthorEntityCard title={block.title} entityId={block.entity_id} data={block.data} />;
    case "funding":
      return <FundingEntityCard title={block.title} entityId={block.entity_id} data={block.data} />;
    default:
      return <p className="my-2 text-sm text-muted">暂不支持此实体的展示。</p>;
  }
}
