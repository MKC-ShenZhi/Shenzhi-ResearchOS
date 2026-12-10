/**
 * 知识底座（论文检索 / 详情 / 关系图谱）前端契约类型。
 *
 * 契约来源：知识底座科研组 Contract（同学调研确认）。
 * 稳定依赖字段：
 *   Search   → id / imageId / title / abstract / authors / year / venue / keywords / subjects / topics / score / rank
 *   Detail   → 同上 + doi / pdfUrl / citationCount / referenceCount
 *   Graph    → rootId / nodes[{id,kind,label,properties}] / edges[{sourceId,targetId,relation,description,weight}]
 *
 * 约定：
 * - id 一律作为 opaque string 使用，禁止解析内部格式
 * - year / citationCount 等为 null 表示上游未提供，不等于 0，UI 不得显示为 0
 * - kind / relation 是开放字符串，未知类型必须有默认展示
 */

/** 论文搜索请求参数 */
export interface KnowledgeSearchParams {
  query: string;
  topK: number;
  /** 论文检索分页偏移；不传时保持非分页调用方的原有行为 */
  offset?: number;

  yearFrom: number | null;
  yearTo: number | null;

  venue: string[];
  author: string[];
  keyword: string[];
  subject: string[];
}

/** 论文搜索响应；上游无总数，使用 look-ahead 结果判断是否还有下一页 */
export interface KnowledgeSearchResponse {
  results: KnowledgePaperHit[];
  hasMore?: boolean;
}

export interface KnowledgeSubjectSearchResponse {
  results: KnowledgePaperHit[];
  total: number;
}

/** ShenZhi 产品契约；不暴露科研组原始会议字段。 */
export interface KnowledgeConference {
  topic?: string | null;
  description?: string | null;
  ccf?: string | null;
  name: string;
  paperCount: number;
  years: number[];
  yearCount: number;
}

export interface KnowledgeConferenceListResponse {
  items: KnowledgeConference[];
  snapshotUpdatedAt?: string;
  snapshotStale?: boolean;
}

export interface KnowledgePaperBrowseParams {
  conference: string;
  year: number;
  limit: number;
  offset: number;
}

export interface KnowledgePaperBrowseResponse {
  results: KnowledgePaperHit[];
  total: number;
  limit: number;
  offset: number;
}

/** 主题广场卡片；imagePath 使用前端可直接访问的 public 路径。 */
export interface KnowledgeTopic {
  taxonomy?: string;
  matchingEnabled?: boolean | null;
  id: string;
  imagePath: string | null;
  nameZh: string;
  nameEn: string;
  author: string | KnowledgeTopicAuthor | null;
  descriptionZh: string;
  /** 详情页使用的完整介绍；缺省时回退到 descriptionZh。 */
  descriptionDetail?: string | null;
  descriptionEn: string;
  followersCount: number;
  /** 实时关注状态和人数由平台互动接口单独返回。 */
  isFollowing?: boolean;
  /** OpenAlex Subfield ID。 */
  category: string;
  categoryName: string;
  subjectQuery: string;
  paperCount: number;
  enabled: boolean;
}

export interface KnowledgeTopicAuthor {
  id: string;
  name: string;
  avatarUrl?: string | null;
  isVerified?: boolean;
}

export interface KnowledgeCreator {
  id: string;
  name: string;
  avatarUrl?: string | null;
  bio: string;
  topicCount: number;
  isVerified: boolean;
}

export interface KnowledgeTopicCategory {
  id: string;
  name: string;
  total: number;
}

export interface KnowledgeTopicListResponse {
  items: KnowledgeTopic[];
  total: number;
  categories: KnowledgeTopicCategory[];
}

export interface KnowledgeScholarSearchParams {
  query: string;
  limit?: number;
  offset?: number;
}

export interface KnowledgeScholarSummary {
  id: string;
  name: string;
  paperCount: number;
  provenance: unknown;
}

export interface KnowledgeScholarSearchResponse {
  results: KnowledgeScholarSummary[];
}

export interface KnowledgeScholarReference {
  id: string;
  name: string;
}

export interface KnowledgeScholarPaper {
  id: string;
  title: string;
  year: number | null;
}

export interface KnowledgeScholarDetail extends KnowledgeScholarSummary {
  years: number[];
  conferences: string[];
  topics: string[];
  funding: string[];
  institutions: string[];
  coauthors: KnowledgeScholarReference[];
  papers: KnowledgeScholarPaper[];
}

export interface KnowledgeFundingSearchParams {
  query?: string;
  limit?: number;
  offset?: number;
}

export interface KnowledgeFundingSummary {
  id: string;
  name: string;
  paperCount: number;
  provenance: unknown;
}

export interface KnowledgeFundingSearchResponse {
  results: KnowledgeFundingSummary[];
}

/** 搜索结果单条（论文） */
export interface PaperTopic {
  id: string;
  nameZh: string | null;
  nameEn: string;
}

export interface KnowledgePaperHit {
  id: string;
  /** 上游真实图片标识；null 表示未提供，不从论文 id 推断。 */
  imageId: string | null;
  title: string;
  abstract: string | null;
  authors: string[];
  year: number | null;
  venue: string | null;
  keywords: string[];
  subjects: string[];
  topics?: PaperTopic[];
  /** 相关性得分（非百分比） */
  score: number | null;
  rank: number | null;
  provenance: unknown;
}

/** 论文详情 */
export interface KnowledgePaperAuthorProfile {
  name: string;
  scholarId: string | null;
  avatarPath: string | null;
}

export interface KnowledgePaperAuthor {
  name: string;
  scholarId: string | null;
  avatarPath: string | null;
  institutions: KnowledgePaperInstitution[];
}

export interface KnowledgePaperInstitution {
  name: string;
  id: string | null;
  path: string | null;
}

export interface KnowledgePaperDetail {
  codeUrl?: string | null;
  id: string;
  title: string;
  abstract: string | null;
  /** Compatible author-name list. */
  authors: string[];
  authorProfiles?: KnowledgePaperAuthorProfile[];
  institutions?: KnowledgePaperInstitution[];
  /** Author identity, avatar and affiliation supplied by the detail endpoint. */
  authorDetails?: KnowledgePaperAuthor[] | null;
  /** Snake-case payloads can still arrive from legacy upstream responses. */
  author_details?: KnowledgePaperAuthor[] | null;
  year: number | null;
  venue: string | null;

  doi: string | null;
  pdfUrl: string | null;

  keywords: string[];
  subjects: string[];
  topics?: PaperTopic[];

  /** null = 上游未提供，禁止显示为 0 */
  citationCount: number | null;
  referenceCount: number | null;

  provenance: unknown;
}

export interface ReadingHistoryItem extends KnowledgePaperDetail {
  paper_id: string;
  last_viewed_at: string;
}

export interface ReadingHistoryResponse {
  items: ReadingHistoryItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface CollectionPaperItem extends KnowledgePaperDetail {
  paper_id: string;
  added_at: string;
  is_available: boolean;
}

export interface CollectionPaperListResponse {
  items: CollectionPaperItem[];
  total: number;
  page: number;
  page_size: number;
}

/** 图谱节点 kind 是开放字符串；这里只列出当前已知类型，未知类型默认展示 */
export type KnowledgeNodeKind =
  | "Paper"
  | "Author"
  | "Method"
  | "Topic"
  | "Conference"
  | "Funding"
  | "Institution"
  | "Venue"
  | (string & {});

export interface KnowledgeGraphNodeProperties {
  year?: number | null;
  venue?: string | null;
  abstract?: string | null;
  authors?: string[];
  doi?: string | null;
  pdfUrl?: string | null;
  external?: boolean | null;
  /** 其余开放属性 */
  [key: string]: unknown;
}

export interface KnowledgeGraphNode {
  id: string;
  kind: KnowledgeNodeKind;
  label: string;
  properties: KnowledgeGraphNodeProperties;
  provenance: unknown;
}

/** relation 是开放字符串；CITES 语义统一为 sourceId 引用了 targetId */
export type KnowledgeGraphRelation =
  | "CITES"
  | "AUTHORED_BY"
  | "PROPOSES"
  | "USES_AS_BASELINE"
  | "HAS_TOPIC"
  | "PUBLISHED_IN"
  | "FUNDED_BY"
  | "AFFILIATED_WITH"
  | "PART_OF"
  | (string & {});

export interface KnowledgeGraphEdge {
  sourceId: string;
  targetId: string;
  relation: KnowledgeGraphRelation;
  description: string | null;
  weight: number | null;
  provenance: unknown;
}

export interface KnowledgeGraph {
  rootId: string;
  nodes: KnowledgeGraphNode[];
  edges: KnowledgeGraphEdge[];
  /** Backend provenance is retained for downstream diagnostics and attribution. */
  provenance?: unknown;
}

export type KnowledgeOverviewStatus =
  | "available"
  | "empty"
  | "unsupported"
  | "pending"
  | "error";

export interface KnowledgeOverviewTag {
  name: string;
  count: number | null;
}

export interface KnowledgeOverviewPaperLibrary {
  paperCount: number | null;
  status: KnowledgeOverviewStatus;
  popularTags: KnowledgeOverviewTag[];
  recentPapers: KnowledgePaperDetail[];
}

export interface KnowledgeOverviewHighlight {
  id: string;
  name: string;
  count: number | null;
  status: KnowledgeOverviewStatus;
  metadata: Record<string, unknown>;
}

export interface KnowledgeOverviewResearchAsset {
  count: number | null;
  supported: boolean;
  status: KnowledgeOverviewStatus;
}

export interface KnowledgeOverviewResponse {
  asOf: string;
  scope: string;
  paperLibrary: KnowledgeOverviewPaperLibrary;
  scholarHighlights: KnowledgeOverviewHighlight[];
  topicHighlights: KnowledgeOverviewHighlight[];
  researchAssets: {
    total: number | null;
    status: KnowledgeOverviewStatus;
    highlights: KnowledgeOverviewHighlight[];
    byType: Record<string, KnowledgeOverviewResearchAsset>;
    coverage: Record<string, boolean>;
  };
  graphPreview: {
    supported: boolean;
    status: KnowledgeOverviewStatus;
    rootPaperId: string | null;
    nodes: KnowledgeGraphNode[];
    edges: KnowledgeGraphEdge[];
  };
}

export interface KnowledgePersonalOverviewResponse {
  authRequired: boolean;
  folders: Array<{
    id: number;
    name: string;
    isDefault: boolean;
    paperCount: number;
  }>;
  recentPapers: Array<KnowledgePaperDetail & {
    paper_id: string;
    last_viewed_at: string;
  }>;
}

export type KnowledgeMixedSearchType =
  | "paper"
  | "scholar"
  | "topic"
  | "project"
  | "patent"
  | "funding"
  | "graph";

export interface KnowledgeMixedSearchParams {
  query: string;
  types: KnowledgeMixedSearchType[];
  limit?: number;
  cursor?: string | null;
}

export interface KnowledgeMixedSearchResult {
  type: KnowledgeMixedSearchType;
  id: string;
  title: string;
  summary: string | null;
  metadata: Record<string, unknown>;
  action: string | null;
}

export interface KnowledgeMixedSearchResponse {
  results: KnowledgeMixedSearchResult[];
  supportedTypes: KnowledgeMixedSearchType[];
  unsupportedTypes: KnowledgeMixedSearchType[];
  failedTypes: KnowledgeMixedSearchType[];
  nextCursor: string | null;
}

/** Backend-supported graph depth. */
export type KnowledgeGraphDepth = 1 | 2;

/** 错误码（契约统一） */
export type KnowledgeErrorCode =
  | "INVALID_ARGUMENT"
  | "NOT_FOUND"
  | "RATE_LIMITED"
  | "UPSTREAM_UNAVAILABLE"
  | "TIMEOUT"
  | "CONTRACT_VIOLATION"
  | "UNKNOWN";

/** 统一错误对象 */
export interface KnowledgeApiError {
  code: KnowledgeErrorCode;
  message: string;
  retryable: boolean;
  requestId: string | null;
}

/** 关联论文方向（依据 CITES 语义推导） */
export type KnowledgeRelationDirection = "reference" | "citation" | "both";

/** 图谱中的关联论文（左栏列表用） */
export interface KnowledgeRelatedPaper {
  id: string;
  title: string;
  year: number | null;
  venue: string | null;
  authors: string[];
  citationCount: number | null;
  relationDirection: KnowledgeRelationDirection;
}

/** 当前已知图谱关系展示元信息 */
export const KNOWLEDGE_RELATION_LABELS: Record<string, string> = {
  CITES: "引用",
  AUTHORED_BY: "作者",
  PROPOSES: "提出",
  USES_AS_BASELINE: "基线对比",
  HAS_TOPIC: "主题",
  PUBLISHED_IN: "发表于",
  FUNDED_BY: "资助",
  AFFILIATED_WITH: "所属机构",
  PART_OF: "属于",
};
