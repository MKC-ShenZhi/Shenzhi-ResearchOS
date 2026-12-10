# V1 模块边界

- `apps/web/app`：URL 和薄页面入口。保留 `/agents`、`/agents/deep-research`、`/agents/auto-research`、`/agents/deep-search`。
- `features/agent-chat`：深知 AI 主对话（`/agents`），经 `clients/backend/agent.ts` 调用 FastAPI Agent 产品 API（`/api/v2/agent/*`）；产品 SSE 契约保留。论文详情助手（`features/knowledge/paper`）的问题与导读仍使用 Agent Runtime；选段与摘要翻译由 `use-paper-translation.ts` 经 `clients/backend/paper-translation.ts` 调用独立的 FastAPI `/api/v1/papers/{paper_id}/translation`，由 Backend 按 `PAPER_TRANSLATION_PROVIDER` 选择百度、有道或 Microsoft Translator 适配器。无状态论文助手的独立 Task JSON 入口为 `/api/v2/agent/submissions`。论文助手的错误气泡与 Markdown 渲染在 `features/knowledge/paper/components`，公共 Composer 及其兜底配置在 `components/common/composer`，匿名数据认领在 `components/auth`。`features/deep-research`、`features/auto-research`：各自业务。旧 deep-search 是静态搜索结果原型，归 `features/search``。

论文翻译的执行时限、供应商 QPS 与排队上限由 Backend 环境变量控制；跨实例配额与供应商尝试/成功字符写入 Backend PostgreSQL。账号删除会同步清理用量记录，周期维护按配额保留窗口清除过期行。完整设置和计费边界见 [论文翻译服务](paper-translation.md)。
- `clients/backend`：HTTP、SSE 和 Next BFF 转发；不在 `lib/api` / `services/backend` 保留重复实现。
- `components/common`：跨 Feature 布局/图谱/静态引用；`components/ui`：基础组件。
- `apps/backend/app/api`：校验、身份边界与响应；`schemas`：输入约束；`services`：实际业务；`core`：配置/身份/错误；`main.py`：应用、路由、生命周期。
- 外部 Research Capability 原则上统一由 ShenZhi FastAPI 按 `api → services → integrations/<capability> → 上游科研组 API` 接入，前端领域 Client 只依赖 ShenZhi Backend Contract，不直接连接科研组服务。
- Knowledge Base 是当前已经落地的实例，按 `api → services → integrations/knowledge → 上游知识底座科研组 API` 调用；`client`、上游 `schemas`、`adapter`、`exceptions` 各自保持边界。Deep Research、Auto Research 尚未建立对应 Integration，后续仅在真实职责出现时按同一规则接入。
- 不为形式建立空 `models`、`clients/ai` 或其他无独立职责的客户端层；有明确职责的科研接口放入对应 `integrations/<capability>`。
- Auth 保持 `apps/web/lib/auth` + Better Auth + PostgreSQL，不迁入 B 的账号实现。
- 会议DDL（会议截稿）`/submit` 由 `features/submit` 经 `clients/backend/conferences` 调用 FastAPI `conferences` API；时区换算、当届选择、排序与筛选在 `app/services/conferences.py`，数据为 `scripts/publish_conference_deadlines.py` 生成的打包快照，详见 [会议截稿](../conferences/README.md)。
- 首页论文发现由 `features/search` 的单一无限流经 `clients/backend/discovery`（登录用户为 `clients/backend/recommendations`）调用 FastAPI。Feed 由多个数据源组成：`daily`（候选池离线生成的每日候选）、`trending`（平台热度）、`personal`（个人推荐）、`fallback`（随包快照，只在实时数据源不足时追加）。所有数据源经 `app/services/home_feed/rules.py` 统一准入，由 `app/services/home_feed/composer.py` 按每屏配额组装；新增数据源只需产出候选论文并登记配额。候选池同步与每日候选生成由 API 进程内的调度器负责（`BACKGROUND_JOBS_ENABLED`），首页请求时不访问知识底座。详见 [后端 README · 首页论文数据源](../../apps/backend/README.md#首页论文数据源)。
- 我的文献库由 `features/my-library/MyLibraryPage.tsx` 组合，文件夹、统一文献列表、阅读历史、点赞面板与收藏选择器位于其 `components/`；阅读状态固定外观在 `constants/folders.ts`，自定义文件夹的图标与颜色预设在 `constants/folder-appearance.ts`，由 `components/folder-appearance-picker.tsx` 选择。`app/knowledge/papers/page.tsx` 保留既有 URL，仅负责调用文献库页面。
- 论文卡片：首页 `PaperCard`（`features/search`）与检索类列表的 `KnowledgeResultCard`（检索、会议、基金、Topic、相关论文、阅读历史）共用 `features/knowledge/paper/components/paper-card-layout.tsx` 版式，年份、作者、会议配色与 Topic 选取规则集中在 `features/knowledge/paper/paper-card-model.ts`；数据转换、埋点与底部操作由各自卡片提供。新增论文卡片列表优先复用该版式，不另写一套。

Agent 对话的结构与接口见 [Agent Framework 与产品接入](../agent/README.md)；匿名身份引导与登录后认领见 [认证架构](../auth/ARCHITECTURE.md#anonymous-identity-and-claim)。旧 Chat 链路已整体移除，历史方案见 [迁移记录](../dev/records/chat/MIGRATION.md)。
