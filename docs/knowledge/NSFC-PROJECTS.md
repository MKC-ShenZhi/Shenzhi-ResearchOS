# 国自然项目接入

项目基金库（`/knowledge/funding`）默认展示国自然项目目录，经 Next.js BFF、FastAPI Knowledge Service 和 NSFC Adapter 请求底座。批准号是项目主键，详情将单项目图谱投影为依托单位、人员和成果论文。点击详情的研究关键词可按该字段精确筛选。目录每批加载 20 条，滚动接近列表底部时追加。返回基金库时保留搜索词和关键词筛选，并可复用前端缓存中的批次。「基金与关联论文」页签提供基金候选和关联论文查询。

## 数据源

FastAPI 使用后端已有的 `KNOWLEDGE_BASE_API_URL` 请求国自然项目。目录总数以底座返回的 `total` 为准，底座请求失败时沿用 Knowledge 错误契约。

ShenZhi 的目录和详情 API 使用 `/api/v1/knowledge/projects` 和 `/api/v1/knowledge/projects/{award_number}`。旧 `/api/v1/knowledge/nsfc-projects` 路径仍可兼容调用。FastAPI 按每页条数缓存无筛选的首批成功响应，每个进程最多保留 50 项，有效期 5 分钟。前端按搜索词和关键词保存已加载批次，有效期 5 分钟，离开页面后缓存保留 10 分钟。

## 底座 API 契约

| 请求 | 成功响应 |
| --- | --- |
| `GET /api/retrieval/projects?q=&limit=20&offset=0` | `{ "items": [...], "total": 617 }`。`total` 是过滤后的总数；`items` 每项是项目属性，需含 `award_number`、`name`、`award_year`、`project_status`、`host_institutions`（元素含 `name`），可含 `program_id`、`research_topics`、`summary`、`principal_investigators`（元素含 `name/role`）和 `output_papers`（论文 ID 列表，用于目录计数）。空查询返回分页目录，`limit` 为 1–50。可选的 `keyword` 必须匹配 `research_topics` 中的完整关键词，忽略大小写和首尾空格，与 `q` 同时提供时须同时满足两者。 |
| `GET /api/retrieval/projects/{award_number}` | `{ "graph": { "nodes": [...], "edges": [...] } }`。保留导出的 `id/label/properties` 和 `source/target/type` 结构。项目节点 ID 是 `project:{award_number}`，项目属性另含 `principal_investigators`（元素含 `name/role`），可含 `summary`、`start_date`、`end_date`、`source_url`。项目的 `PRODUCES_PAPER` 边指向 `Paper` 节点，论文属性含 `title`，可含 `source_url`。未知批准号返回 404。 |

详情以项目属性中的 `PI` 角色展示负责人。项目和成果链接取对应节点提供的 HTTPS 地址。

## 项目详情分类

详情新增可选的 agencies 和 programCategories 数组，分别展示资助机构和计划大类。适配器仅采纳当前 Project 出发的 FUNDED_BY_AGENCY 和 BELONGS_TO_PROGRAM 关系，并校验目标节点类型。空值过滤、同名去重。旧图谱缺少分类关系时返回空数组，页面隐藏对应字段。列表项增加完整 programId（与底座 program_id 一致），program 仍为去前缀展示名。

## 基金导引

项目基金库从知识底座根目录定位“基金”，按节点 ID 逐层加载。目录中的 paper、supporting_project 引用分别打开论文详情、国自然项目详情。partial 节点显示“部分收录”。项目检索沿用独立的项目列表与关键词分页。

- GET `/api/v1/knowledge/funding/navigation` 可传正整数 `parent_id`。平台按上游顺序返回节点及引用。
- GET `/api/v1/knowledge/funding/entity` 接收 `target_id`。平台分别展示 `navigationCategories`（导引分类）与 `programCategory`（项目数据分类）。

## 国自然项目组合筛选

页面通过 `GET /api/v1/knowledge/projects/browse` 读取结果、总数及下拉选项。支持项目类别、批准年份、状态、依托单位、有成果论文、关键词和自由文本组合查询。结果按批准年份排序，同年按批准号排列，排序后分页。进入详情再返回时恢复条件与页码。

FastAPI 在后台同步底座目录树和完整项目列表，分别校验并发布到 PostgreSQL 的 `knowledge_project_snapshot` 表。同步沿用 `BACKGROUND_JOBS_ENABLED` 开关，每 30 分钟刷新，失败后间隔 5 分钟重试。多进程通过数据库认领每个任务。最近一次完整快照最多可用 24 小时。首次部署应用迁移后，可在后端工作目录运行 `uv run --locked python -m app.services.knowledge.funding_sync` 预同步，使用和后端相同的环境变量。

基金索引的来源、分类、示例、搜索、分页和组合筛选从平台快照读取。快照未就绪时返回可重试的 503，页面请求不触发底座拉取。可关联的分类按底座返回的原始 program_id 查询，一个上级分类可以对应多个 program_id。缺少项目映射的目录展示底座提供的项目示例，按当前分类筛选。组合筛选使用列表提供的批准年份和状态。详情仍按批准号按需查询底座。
