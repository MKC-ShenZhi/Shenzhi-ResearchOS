/** Message schema v1. Extend the block discriminator here when a type ships. */
import { z } from "zod";
import type { SseEvent } from "./sse";
import { markdownCitationIds } from "./message-citations";

const identifier = z.string().min(1);
const status = z.enum(["running", "done", "failed", "stopped", "timeout", "awaiting_input"]);

export const markdownBlockSchema = z.object({
  id: identifier,
  type: z.literal("markdown"),
  content: z.string(),
}).strict();

function imageResourceUrl(value: string): boolean {
  if (!value || /[\s\\\x00-\x1f\x7f]/u.test(value)) return false;
  if (value.startsWith("/") && !value.startsWith("//")) return true;
  try {
    const url = new URL(value);
    return /^https?:\/\//i.test(value) && ["http:", "https:"].includes(url.protocol)
      && !!url.hostname && !url.username && !url.password && url.port !== "0";
  } catch { return false; }
}

export const imageBlockSchema = z.object({
  id: identifier.refine((value) => /\S/u.test(value)),
  type: z.literal("image"),
  url: z.string().refine(imageResourceUrl, "Invalid image resource URL"),
  alt: z.string().nullable().optional(),
  caption: z.string().nullable().optional(),
  reference_ids: z.array(identifier.regex(/^[A-Za-z0-9_.:-]+$/)).nullable().optional(),
}).strict();

const nonBlank = identifier.refine((value) => /\S/u.test(value));
function authenticatedFileUrl(value: string): boolean {
  if (/[\s\\\x00-\x1f\x7f]/u.test(value) || !value.startsWith("/api/v2/agent/session/")) return false;
  const [pathname, queryString = ""] = value.split("?");
  if (value.includes("#") || value.split("?").length !== 2
    || !/^\/api\/v2\/agent\/session\/[A-Za-z0-9_-]+\/file$/.test(pathname)) return false;
  const pairs = [...new URLSearchParams(queryString)];
  const query = new Map(pairs);
  if (query.size !== pairs.length || !query.has("path")
    || pairs.some(([key]) => !["path", "download"].includes(key))
    || !["true", "false"].includes(query.get("download") ?? "false")) return false;
  const path = query.get("path")!;
  return !!path && !/[\\:\x00-\x1f\x7f]/u.test(path)
    && path.split("/").every((part) => !!part && part !== "." && part !== "..");
}

export const fileBlockSchema = z.object({
  id: nonBlank,
  type: z.literal("file"),
  filename: nonBlank.refine((value) => !/[\/\\\x00-\x1f\x7f]/u.test(value) && ![".", ".."].includes(value)),
  url: z.string().refine(authenticatedFileUrl, "File URL must use the authenticated session file endpoint"),
  mime_type: z.string().regex(/^[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,126}\/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,126}$/),
}).strict();

export const paperCardSchema = z.object({
  authors: z.array(nonBlank).nullable().optional(),
  year: z.number().int().min(1000).refine((value) => value <= new Date().getUTCFullYear() + 1).nullable().optional(),
  venue: nonBlank.nullable().optional(),
  abstract: z.string().nullable().optional(),
}).strict();

export const authorAffiliationSchema = z.object({
  institution: z.string().nullable().optional(),
  position: z.string().nullable().optional(),
}).strict();

const authorCount = z.number().int().nonnegative().nullable().optional();
export const authorMetricsSchema = z.object({
  source_work_count: authorCount,
  citation_count: authorCount,
  h_index: authorCount,
  i10_index: authorCount,
}).strict();

export const authorDataSchema = z.object({
  name_zh: z.string().nullable().optional(),
  name_en: z.string().nullable().optional(),
  avatar_path: z.string().refine(imageResourceUrl, "Invalid avatar resource URL").nullable().optional(),
  affiliations: z.array(authorAffiliationSchema).nullable().optional(),
  topics: z.array(z.string()).max(3).nullable().optional(),
  bio_zh: z.string().nullable().optional(),
  bio_en: z.string().nullable().optional(),
  metrics: authorMetricsSchema.nullable().optional(),
}).strict();

export const fundingDataSchema = z.object({
  funding_type: z.string().nullable().optional(),
  program_category: z.string().nullable().optional(),
  navigation_categories: z.array(z.string()).nullable().optional(),
  paper_count: z.number().int().nonnegative().nullable().optional(),
}).strict();

const knowledgeEntityFields = {
  id: nonBlank,
  type: z.literal("knowledge_entity"),
  entity_id: nonBlank,
  title: nonBlank,
};
const referencedEntityFields = {
  ...knowledgeEntityFields,
  reference_ids: z.array(identifier.regex(/^[A-Za-z0-9_.:-]+$/)).nullable().optional(),
};
export const knowledgeEntityBlockSchema = z.discriminatedUnion("entity_type", [
  z.object({ ...referencedEntityFields, entity_type: z.literal("paper"), data: paperCardSchema.nullable().optional() }).strict(),
  z.object({ ...knowledgeEntityFields, entity_type: z.literal("author"), data: authorDataSchema.nullable().optional() }).strict(),
  z.object({ ...knowledgeEntityFields, entity_type: z.literal("funding"), data: fundingDataSchema.nullable().optional() }).strict(),
  z.object({ ...referencedEntityFields, entity_type: z.literal("topic"), data: z.null().optional() }).strict(),
]);

export const referenceSchema = z.object({
  id: identifier.regex(/^[A-Za-z0-9_.:-]+$/),
  type: z.enum(["paper", "author", "institution", "webpage", "dataset", "funding"]),
  title: z.string().min(1),
  url: z.string().nullable().optional(),
  entity_id: z.string().nullable().optional(),
  authors: z.array(z.string()).nullable().optional(),
  year: z.number().int().nullable().optional(),
  venue: z.string().nullable().optional(),
  doi: z.string().nullable().optional(),
  abstract: z.string().nullable().optional(),
}).strict().refine((reference) => reference.abstract == null || ["paper", "webpage"].includes(reference.type),
  "Abstract is supported only for paper and webpage references");

// Preserve future blocks as opaque data so the dispatcher can show a fallback.
// A malformed known block must fail validation rather than entering the fallback.
const unknownBlockSchema = z.object({
  id: identifier, type: identifier.refine((value) => !["markdown", "image", "knowledge_entity", "file"].includes(value)),
}).catchall(z.unknown());
const blockSchema = z.union([markdownBlockSchema, imageBlockSchema, knowledgeEntityBlockSchema, fileBlockSchema, unknownBlockSchema]);
export const agentMessageSchema = z.object({
  id: identifier,
  role: z.literal("assistant"),
  status,
  created_at: z.number().finite().nonnegative(),
  schema_version: z.literal(1),
  metadata: z.record(z.string(), z.unknown()).nullable().optional(),
  blocks: z.array(blockSchema),
  references: z.array(referenceSchema),
}).strict().superRefine((message, context) => {
  for (const key of ["blocks", "references"] as const) {
    const ids = message[key].map((item) => item.id);
    if (new Set(ids).size !== ids.length) {
      context.addIssue({ code: "custom", path: [key], message: "Duplicate ID" });
    }
  }
  const ids = new Set(message.references.map((reference) => reference.id));
  for (const block of message.blocks) {
    if ((block.type === "image" || block.type === "knowledge_entity") && "reference_ids" in block && Array.isArray(block.reference_ids)) {
      for (const id of block.reference_ids ?? []) {
        if (!ids.has(id)) context.addIssue({ code: "custom", path: ["blocks"], message: "Unresolved block reference" });
      }
    }
    if (block.type !== "markdown" || typeof block.content !== "string") continue;
    for (const id of markdownCitationIds(block.content)) {
      if (!ids.has(id)) context.addIssue({ code: "custom", path: ["blocks"], message: "Unresolved citation" });
    }
  }
});

export type AgentMessage = z.infer<typeof agentMessageSchema>;
export type MarkdownBlock = z.infer<typeof markdownBlockSchema>;
export type ImageBlock = z.infer<typeof imageBlockSchema>;
export type FileBlock = z.infer<typeof fileBlockSchema>;
export type KnowledgeEntityBlock = z.infer<typeof knowledgeEntityBlockSchema>;
export type PaperCard = z.infer<typeof paperCardSchema>;
export type AuthorData = z.infer<typeof authorDataSchema>;
export type AuthorAffiliation = z.infer<typeof authorAffiliationSchema>;
export type AuthorMetrics = z.infer<typeof authorMetricsSchema>;
export type FundingData = z.infer<typeof fundingDataSchema>;
export type ContentBlock = AgentMessage["blocks"][number];
export type Reference = z.infer<typeof referenceSchema>;

export function isMarkdownBlock(block: ContentBlock): block is MarkdownBlock {
  return block.type === "markdown" && typeof block.content === "string";
}

export function isImageBlock(block: ContentBlock): block is ImageBlock {
  return block.type === "image" && typeof block.url === "string";
}

export function isFileBlock(block: ContentBlock): block is FileBlock {
  return block.type === "file" && typeof block.filename === "string" && typeof block.url === "string";
}

export function isKnowledgeEntityBlock(block: ContentBlock): block is KnowledgeEntityBlock {
  return block.type === "knowledge_entity" && typeof block.entity_id === "string" && typeof block.title === "string";
}

// API v2 adds its own version at the event envelope, outside the AIMessage.
const envelope = { schema_version: z.literal(1).optional() };
const messageEventSchemas = {
  message_start: z.object({ ...envelope, message: agentMessageSchema.refine((message) => message.status === "running") }).strict(),
  block_start: z.object({ ...envelope, message_id: identifier, block: blockSchema }).strict(),
  block_delta: z.object({ ...envelope, message_id: identifier, block_id: identifier, delta: z.string() }).strict(),
  block_end: z.object({ ...envelope, message_id: identifier, block_id: identifier }).strict(),
  reference_upsert: z.object({ ...envelope, message_id: identifier, reference: referenceSchema }).strict(),
  message_end: z.object({ ...envelope, message: agentMessageSchema.refine((message) => message.status !== "running") }).strict(),
};

type MessageEventName = keyof typeof messageEventSchemas;
export type AgentMessageEvent = {
  [Name in MessageEventName]: { event: Name; data: z.infer<typeof messageEventSchemas[Name]>; id?: string }
}[MessageEventName];

export class AgentMessageProtocolError extends Error {
  constructor(cause: unknown) {
    super("回复数据格式异常，请重新连接或刷新结果", { cause });
    this.name = "AgentMessageProtocolError";
  }
}

export function parseAgentMessage(value: unknown, expectedStatus?: AgentMessage["status"]): AgentMessage {
  const parsed = agentMessageSchema.safeParse(value);
  if (!parsed.success) throw new AgentMessageProtocolError(parsed.error);
  if (expectedStatus !== undefined && parsed.data.status !== expectedStatus) {
    throw new AgentMessageProtocolError("Message status differs from its result/turn");
  }
  return parsed.data;
}

export function parseAgentMessageEvent(event: SseEvent): AgentMessageEvent | null {
  if (!Object.hasOwn(messageEventSchemas, event.event)) return null;
  const name = event.event as MessageEventName;
  try {
    const data = messageEventSchemas[name].parse(JSON.parse(event.data));
    return { event: name, data, ...(event.id === undefined ? {} : { id: event.id }) } as AgentMessageEvent;
  } catch (cause) {
    throw new AgentMessageProtocolError(cause);
  }
}
