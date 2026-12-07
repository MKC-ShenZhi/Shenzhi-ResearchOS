# Agent 知识底座工具（Knowledge Tools）

本文档记录 Agent 能力层中面向科研实体（论文、学者、基金）的 `shared` 共享工具设计与字段契约，供后续接入前端对话流结构化卡片（`KnowledgeEntityBlock`）及持续演进时同步维护。

## 架构约定

- **工具组织（按实体拆分的共享工具）**：所有知识底座检索/详情工具统一注册在 [knowledge.py](../../apps/agent/src/agent_app/capabilities/knowledge.py) 中，经 [tool_registry.py](../../apps/agent/src/agent_app/application/tool_registry.py) 以 `layer='shared'` 挂载，默认在快速模式与深度模式下均可用（仅 `citation_graph` 受 `non_fast` 约束），且不依赖特定 Skill 勾选。
- **跨服务边界**：Agent 不直接访问上游知识底座或业务数据库，统一通过 [BackendKnowledgeClient](../../apps/agent/src/agent_app/integrations/backend/knowledge.py) 调用 Backend 内部接口 `/api/v2/agent/internal/knowledge/*`，请求/响应均由 `packages/agent-contracts` 的严格 `WireModel` 校验。
- **职责边界**：Tool 只负责调用知识底座并返回真实、干净的实体字段，不硬耦合前端 Block 包装字段（如 `block.id`、`type='knowledge_entity'`、`entity_type`），由后续消费者/适配层按统一契约组装。
- **可选实体卡片**：`paper_search`、`paper_detail`、`scholar_search`、`scholar_detail`、`funding_search` 返回 `ToolOutput`，content 保留原有模型可见文本，block_candidates 携带完整原始结果；ToolSpec 仅声明能力适配器。Runtime 负责候选注册和精简 ID 清单，LLM 用 `[[block:候选ID]]` 选择展示位置，`capabilities/block_adapters.py` 仅映射实际选中项。Paper 关联现有 References，Author 和 Funding 不携带 reference_ids；详细机制见 [消息块规范](message-blocks.md#可选实体卡片候选与位置选择)。

---

## 已实现实体

### 1. Paper（论文）

| Tool 名称 | Backend 内部接口 | 职责 |
| --- | --- | --- |
| `paper_search` | `POST /internal/knowledge/search` | 混合检索论文，支持 `year_from` / `year_to` / `venue` / `keyword` 过滤 |
| `paper_detail` | `GET /internal/knowledge/papers/{paper_id}` | 按 `paper_id` 获取完整摘要、作者、DOI、PDF 地址及引用计数 |
| `citation_graph` | `GET /internal/knowledge/graph/{paper_id}` | 获取论文引用邻域（`backward` / `forward`）及关联主题（`non_fast`） |

**与前端 `PaperCard` 核验要点**：
- `brief()` 对 `authors` 过滤空白字符串（确保每个元素非空），对空白 `venue` 归一化为 `null`；`year`、`abstract` 与 `paper_id` 保持知识底座原值。
- `paper_search`、`paper_detail` 在裁剪模型简报之外保留完整原始候选；稳定 Backend `id` 对应卡片 `entity_id`（旧简报中的 `paper_id` 也可恢复），标题来自原始 `title`。Adapter 只映射正式 PaperCard 的 `authors/year/venue/abstract`，作者保留完整列表、摘要不按简报长度截断，空白作者与 venue 沿用现有清理规则。
- Paper 卡片关联既有来源 ID；检索简报因预算省略的论文也保留内部候选来源。只有正文实际引用或卡片被选中时才发布来源，卡片与 Markdown 共用 References 去重和编号，不额外查询详情。

---

### 2. Scholar（学者 / Author）

#### Tool 清单与内部桥接

| Tool 名称 | Backend 内部接口 | 对应 Backend Service |
| --- | --- | --- |
| `scholar_search` | `GET /internal/knowledge/scholars/search` | `knowledge_service.search_scholar_profiles` |
| `scholar_detail` | `GET /internal/knowledge/scholars/{scholar_id:path}` | `knowledge_service.get_scholar_profile` |
| `scholar_papers` | `GET /internal/knowledge/scholar-papers` | `knowledge_service.get_scholar_papers` |

#### 字段对齐（与前端 `KnowledgeEntityBlock(entity_type='author')` / `AuthorData` 一致）

Tool 返回及 Wire 契约仅投影以下对齐字段，不透传 `paper_count`、`employment`、`external_ids`、`annual_citations`、`updated_at`、`citation_meta` 等未定义字段：

| 字段 | 类型 | 说明与对齐规则 |
| --- | --- | --- |
| `scholar_id` | `string` | 知识底座稳定 `scholar_id`（对应前端 `entity_id`，严禁按姓名构造） |
| `name_zh` | `string \| null` | 中文姓名（卡片 `title` 优先取 `name_zh`，缺失取 `name_en`；两者皆空不生成卡片） |
| `name_en` | `string \| null` | 英文姓名 |
| `avatar_path` | `string \| null` | 可访问的资源路径（如 `/api/v1/knowledge/scholar-avatar?path=...` 或 `https://...`），非服务器本地路径 |
| `affiliations` | `list[{institution, position}] \| null` | 关联机构与职位，保持知识底座返回顺序 |
| `topics` | `list[string]` | 研究主题列表（`scholar_search` 列表摘要最多保留 3 个，`scholar_detail` 返回完整列表） |
| `bio_zh` | `string \| null` | 中文个人简介（展示优先于 `bio_en`） |
| `bio_en` | `string \| null` | 英文个人简介 |
| `metrics` | `{source_work_count, citation_count, h_index, i10_index} \| null` | 学术统计；各项均为非负整数或 `null`，真实 `0` 必须保留，不得将 `null` 转为 `0` |

---

### 3. Funding（科研资助 / 基金）

#### Tool 清单与内部桥接

| Tool 名称 | Backend 内部接口 | 对应 Backend Service |
| --- | --- | --- |
| `funding_search` | `GET /internal/knowledge/fundings/search` | 并发检索 `knowledge_service.search_nsfc_projects` 与 `search_fundings` 并合并去重 |
| `funding_papers` | `GET /internal/knowledge/funding-papers` | `knowledge_service.search_by_funding` |

#### 字段对齐（与前端 `KnowledgeEntityBlock(entity_type='funding')` / `FundingData` 一致）

不编造资助金额、项目周期、负责人等知识底座未返回的字段：

| 字段 | 类型 | 说明与对齐规则 |
| --- | --- | --- |
| `funding_id` | `string` | 知识底座稳定 `funding_id` 或国自然 `award_number`（对应前端 `entity_id`） |
| `name` | `string` | 基金/项目名称（对应前端 `title`） |
| `funding_type` | `string \| null` | 基金或科研项目类型（如 `'nsfc'`；保留原始值，不自行推断） |
| `program_category` | `string \| null` | 项目档案分类（有数据时返回，无数据时为 `null`） |
| `navigation_categories` | `list[string] \| null` | 导引分类列表（有数据时返回，无数据时为 `null`） |
| `paper_count` | `integer \| null` | 关联论文数（非负整数，真实 `0` 保留，缺失时为 `null` 不得转为 `0`） |

`funding_search` 在模型简报的长度裁剪之外保留全部原始候选，只有 LLM 选中后才映射这四个 FundingData 字段；不追加详情查询。`funding_papers` 仅提供有限论文预览，不注册基金卡片候选，也不以预览数量推算 `paper_count`。可选字段缺失时沿用既有 Web 隐藏规则。

---

## 与 `deep-research` Skill 的联动

- [SKILL.md](../../apps/agent/skills/deep-research/SKILL.md) 已在 `dependencies` 中声明全部 8 个知识底座工具（`paper_*`、`citation_graph`、`scholar_*`、`funding_*`），并在检索路由与工具说明中补充各实体调研规范；[endpoint-notes.md](../../apps/agent/skills/deep-research/references/endpoint-notes.md) 同步记录了各工具的返回结构与降级判断。
