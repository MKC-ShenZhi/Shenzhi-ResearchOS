# P2：PDF 智能标注与笔记系统开发规划

- 项目：Shenzhi-ResearchOS
- 规划日期：2026-12-02
- 目标分支：`feat/paper-reading-iteration`
- 基础分支：`dev`（本轮开发分支起点为 `f35e69e`；P1 收尾提交后继续在同一功能分支）
- P1 收尾提交：`9061655`
- 本文状态：P2 实现前规划；**本文档不代表 P2 代码已经开始或完成**。

## 1. 目标与边界

P2 将现有论文 PDF 阅读区扩展为可保存、恢复的个人标注工作区。登录用户可以在单页 PDF 文本层选择文字，创建半透明高亮或批注、编辑颜色和笔记、搜索筛选本篇记录，并从笔记卡片回到原文。标注由 Backend 持久化，刷新或重新进入论文后恢复。

本规划基于 2026-12-02 仓库中的 `PaperDetailPage`、`PaperPdfViewer`、`PdfDocumentView`、Backend FastAPI/SQLAlchemy/Alembic、Next.js BFF 和 Better Auth 身份转发模式编写。实现必须复用这些现有边界。

### 本阶段包含

- 单个 PDF 页面内的文本选择及靠近选区的工具条。
- 高亮、五种语义颜色、复制、批注、颜色修改和清除。
- 右侧本篇笔记列表、统计、服务端搜索/筛选、编辑、删除及自动保存。
- 单步撤销、页码/原文定位、重进论文后的恢复。
- 登录用户隔离的后端 CRUD、Alembic 迁移和开发记录。

### 本阶段不包含

- 跨 PDF 页面选区、PDF 搜索/全文索引。
- 选段问答、翻译、双语、引用格式转换、专注阅读、音频导读。
- Agent、模型、第三方笔记服务或外部 PDF 存储。
- 替换 `react-pdf`/PDF.js、重写 PDF 分页、PDF 下载或阅读完成逻辑。
- 对共享或正式数据库执行迁移、完整 Playwright 回归、压力测试或全仓性能优化。

## 2. 当前实现与约束

### 阅读器

`apps/web/features/papers/[id]/components/paper-pdf-viewer.tsx` 使用 `react-pdf` 的 `Document`，通过同源 `/api/v1/paper-resource/pdf` 加载现有 Backend PDF 代理。`pdf-document-view.tsx`：

- 加载 PDF 后首先渲染 3 页，IntersectionObserver 每批增加 3 页，滚动根节点是 `PaperPdfViewer` 的可滚动容器。
- 在 `PdfPageFrame` 中渲染 `Page` 和 PDF.js TextLayer；PDF.js 原生 AnnotationLayer 当前关闭。
- 以页面 `data-pdf-frame` 作为框架，并在缩放时保留滚动锚点。
- 通过真实 PDF 页末可见事件维持既有阅读完成状态。

PDF.js 5.4.296 的 `PDFDocumentProxy.fingerprints` 类型为 `(string | null)[]`。从 `Document.onLoadSuccess` 获取 `fingerprints[0]`；为空时标记为指纹不可用，不伪造稳定指纹。

### 身份、API 与持久化

- Web `apiJson` 统一请求同源 `/api/v1`；`app/api/v1/[...path]` BFF 已支持 GET/POST/PATCH/DELETE，负责解析 Better Auth 身份并向 Backend 转发，不传 Cookie 给 Python。无需新建 BFF 路由。
- 前端使用 `expectedUserHeaders(userId)` 作为账号切换前置条件，不作为身份凭据；Backend `require_user` 从已验证 BFF 身份取 `subject_id`，匿名身份返回 401。
- Backend API 采用 `ok(data)` envelope；无内容删除返回 HTTP 204。路由在 `main.py` 显式注册。
- SQLAlchemy 使用 `CHAT_DATABASE_URL` 和 `session_scope()`；迁移由 Backend Alembic 管理。
- 当前唯一迁移头为合并迁移 `030_merge_billing_message`，新迁移为 `031_paper_annotations`，`down_revision = '030_merge_billing_message'`。

### 需遵守的仓库规则

- Web 侧只访问 ShenZhi `/api/v1`，不访问 Knowledge 上游或 PDF URL 来持久化笔记。
- 作者、论文和 PDF 的外部实体不加外键；不扩展 Knowledge 论文数据契约。
- 前端不提供 `user_id`；身份和所有权只能来自服务端 BFF。
- 批注内容不得写入 `localStorage`、URL、日志或遥测；TanStack Query 使用非持久内存缓存，账号切换时移除旧账号标注缓存。
- 用户未登录时仍可阅读、选择和复制文本；创建/保存/修改/删除标注要求登录。
- 不新增依赖，不改 Agent、推荐、收藏/点赞、认证体系或 PDF 资源代理。
- 迁移验证只允许使用显式指定、空的本机隔离 `_migration_test` 数据库；不得从 `CHAT_DATABASE_URL` 自动猜测测试目标，不得触碰共享/正式数据库。

## 3. 数据模型与一致性契约

新增 PostgreSQL 表 `paper_annotations`。一个用户在一篇论文的一次选区对应一行；高亮与批注共用表，不另建重复的 `paper_notes`。

| 字段 | PostgreSQL / Python | 规则 |
|---|---|---|
| `id` | `BIGINT` 主键 | 自动生成；对外作为整数序列化 |
| `user_id` | `TEXT` | 取自 `RequestIdentity.subject_id`；无用户外键 |
| `paper_id` | `TEXT` | 上游 Knowledge 的不透明 ID；无外键 |
| `page_number` | `INTEGER` | PDF 页码从 1 开始，数据库和 Schema 均约束 `>= 1` |
| `kind` | `VARCHAR(16)` | `highlight` 或 `note` |
| `selected_text` | `TEXT` | 非空、去除首尾空白后不为空，最大 20,000 字符 |
| `note_content` | `TEXT NULL` | 初始可空；最大 20,000 字符。编辑中空串代表用户清空了批注 |
| `color` | `VARCHAR(16)` | 固定集合 `yellow / green / blue / pink / purple`；不接受 CSS 值 |
| `anchor` | SQLAlchemy `JSON` / JSONB on PostgreSQL | 归一化页面位置及短上下文；由 Pydantic 完整校验 |
| `document_fingerprint` | `VARCHAR(128) NULL` | 保存 PDF.js 指纹；为空时标记为版本未知，仍允许保存用户内容，但恢复时必须按版本不确定流程处理 |
| `version` | `INTEGER` | 初始值 1；每次有效 PATCH 原子递增，删除不递增 |
| `created_at` | `TIMESTAMPTZ` | 服务端 `now()` |
| `updated_at` | `TIMESTAMPTZ` | 服务端默认 `now()`；每次有效修改更新 |

数据库约束：`page_number > 0`、`kind IN ('highlight','note')`、`color IN (...)`、`length(btrim(selected_text)) > 0`、`version > 0`、批注长度上限。应用 Schema 另限制锚点版本、旋转角度、页尺寸、矩形数和矩形边界。

索引：

```text
(user_id, paper_id, page_number, created_at DESC, id DESC)
(user_id, paper_id, updated_at DESC, id DESC)
```

所有读取、统计、更新、删除都必须同时限定 `user_id + paper_id`；更新/删除再限定 `annotation_id`。不能只用 `id` 查询后修改。计数和分页总数必须受相同过滤条件约束。

### 选区锚点 JSON

```json
{
  "version": 1,
  "prefix": "选区前的短上下文",
  "suffix": "选区后的短上下文",
  "pageWidth": 612,
  "pageHeight": 792,
  "rotation": 0,
  "rects": [
    { "x": 0.12, "y": 0.24, "width": 0.63, "height": 0.025 }
  ]
}
```

- x/y 是页面左上为原点的归一化比例；width/height 为归一化长度。
- `pageWidth/pageHeight` 来自 `PDFPageProxy.getViewport({ scale: 1 })`，按 PDF.js 页面内置旋转（0/90/180/270）计算，单位为 PDF point；不是 CSS 像素或当前缩放尺寸。`rotation` 记录同一 scale-1 viewport 的内置旋转；矩形按该显示方向的页面左上原点归一化。阅读缩放不改变锚点；旋转或尺寸语义变化时必须走版本/旋转一致性检查，不得把 zoom 后 CSS 尺寸写入锚点。
- 每个矩形满足 `0 <= x,y < 1`、`0 < width,height <= 1`、`x+width <= 1`、`y+height <= 1`。
- 至少一个、最多 100 个矩形；最大边不跨出页面。
- `pageWidth/pageHeight` 必须为有限正数，且 <= 10,000；`rotation` 只能为 0/90/180/270。
- `prefix/suffix` 最长 200 字符，允许空值；其用途是在同页 PDF 版本变化时判断唯一原文候选。
- 浏览器坐标只用于本次弹出菜单定位，绝不发送到后端。

创建时使用 `Range.getClientRects()` 读取所有文本行矩形，裁切到所属 PDF 页面容器，再换算为 0～1 比例；过滤零面积/容器外矩形并合并同一行重叠小片。文本选区必须完整属于且仅属于一个 `.textLayer` 和一个 `data-pdf-page-number` 页面。跨页/普通 HTML 选区不触发工具条。

## 4. API 契约

FastAPI Router 使用 `APIRouter(tags=['paper-annotations'])` 并显式声明下列 `/api/v1/...` 路径，由 `main.py` 注册。全部路由使用 `Depends(require_user)`。请求模型禁止额外字段，尤其不接受 `user_id`。

### GET 列表与计数

```http
GET /api/v1/papers/{paper_id}/annotations?page=1&page_size=50&q=&kind=all
```

该接口只服务笔记列表、搜索和筛选，不作为 PDF 页面的完整覆盖层数据源。覆盖层使用独立接口：

```http
GET /api/v1/papers/{paper_id}/annotations/overlay?page_number=1
```

它返回当前用户、当前论文、指定 PDF 页的全部标注（含 `kind=highlight` 和 `kind=note`），不受笔记搜索、筛选或分页影响。前端按需逐页查询，不为长 PDF 一次加载全部标注。覆盖层与笔记列表使用不同 query key；创建、编辑、删除及撤销须分别更新或失效两类缓存。

- `page >= 1`，`1 <= page_size <= 200`。
- `q` 可选，最长 200 字符；以大小写不敏感的字面包含搜索 `selected_text` 和 `note_content`，不得把用户输入拼为 SQL 模式/正则。
- `kind` 是 `all | note | highlight`；`note` 对应有批注条目，`highlight` 对应纯高亮。全量查询和筛选查询都在数据库分页前完成过滤，以支持超过 200 条时仍能正确搜索和显示总数。
- 排序固定 `created_at DESC, id DESC`，确保稳定分页。
- 响应 envelope `data`：

```json
{
  "items": [], "total": 0, "page": 1, "page_size": 50
}
```

列表项包含：`id, paper_id, page_number, kind, selected_text, note_content, color, anchor, document_fingerprint, version, created_at, updated_at`。

### POST 创建

```http
POST /api/v1/papers/{paper_id}/annotations
Content-Type: application/json
```

请求字段：`page_number, kind, selected_text, note_content?, color, document_fingerprint, anchor`。初次高亮默认为 `yellow`；批注初始 `note_content` 可空，便于先建卡片再编辑。响应 HTTP 201 和完整 `AnnotationItem`。

### PATCH 更新

```http
PATCH /api/v1/papers/{paper_id}/annotations/{annotation_id}
```

请求必须包含 `expected_version` 与至少一个允许字段；允许字段仅为 `note_content` 和 `color`。Schema 拒绝 `page_number/kind/user_id/anchor/id` 等字段。服务使用一次带 `user_id + paper_id + id + version` 条件的更新并递增 version。不存在或不属于当前用户/论文返回统一 404；版本不符返回 HTTP 409，统一整数错误码 `20008`（保留现有统一错误 envelope）；前端通过 `ApiError.code === 20008` 识别版本冲突，响应消息使用稳定的冲突说明，不将字符串错误码写入当前数值型 code 字段。返回体不泄露他人记录。成功响应完整更新后的 `AnnotationItem`。

### DELETE 删除

```http
DELETE /api/v1/papers/{paper_id}/annotations/{annotation_id}?expected_version=3
```

要求 `expected_version`，通过 `user_id + paper_id + id + version` 单条删除；成功 204；没有匹配行返回 404 或版本冲突 409。要求版本可防止旧页面删除已被另一标签更新的批注。

### Pydantic Schema

新增：

- `AnnotationRect`：严格有限数值和归一化边界。
- `AnnotationAnchor`：`version: Literal[1]`、边界、矩形列表和页尺寸校验。
- `AnnotationCreateRequest`：字段长度、页码、枚举、去空白非空原文校验。
- `AnnotationUpdateRequest`：乐观锁版本和 PATCH 非空字段校验。
- `AnnotationItem`、`AnnotationListResponse`：ORM 输出及分页契约。

响应用 Pydantic 序列化 UTC datetime；ID 按 JSON number 返回。不得把 `anchor` 当作 HTML 或 CSS 注入模板。

## 5. P2 前端结构与职责

以下是 P2 新增文件；实现前如仓库已有同职责模块，先复用后再决定是否增加文件，不机械复制空目录。

```text
apps/web/
├── clients/backend/paper-annotations.ts
├── features/papers/[id]/
│   ├── PaperDetailPage.tsx                         [修改：Provider 范围和侧栏接线]
│   ├── annotations/
│   │   ├── types.ts                                [新增：DTO、锚点、选择状态、保存状态]
│   │   ├── anchor.ts                               [新增：纯几何转换、校验、合并、上下文]
│   │   ├── colors.ts                               [新增：五种颜色的标签/样式映射]
│   │   ├── paper-annotations-provider.tsx           [新增：查询、mutations、身份隔离、撤销]
│   │   └── components/
│   │       ├── pdf-selection-toolbar.tsx            [新增：定位、关闭、复制、高亮、批注入口]
│   │       ├── pdf-annotation-layer.tsx             [新增：页面归一化矩形绘制]
│   │       ├── annotation-color-picker.tsx          [新增：有限语义颜色菜单]
│   │       ├── paper-notes-panel.tsx                [新增：计数、搜索、筛选、空/错误状态]
│   │       ├── paper-note-card.tsx                  [新增：原文、颜色、保存状态、操作]
│   │       └── paper-note-editor.tsx                [新增：延迟保存、重试、冲突恢复]
│   └── components/
│       ├── paper-pdf-viewer.tsx                     [修改：传出 PDF 指纹和定位请求]
│       ├── pdf-document-view.tsx                    [修改：页号、指纹、选择、覆盖层、目标页扩展]
│       └── right-panel.tsx                          [修改：用笔记面板替换 P1 占位]
└── tests/knowledge/
    ├── paper-annotation-anchor.test.ts              [新增：纯锚点几何和校验]
    ├── paper-annotations.test.ts                    [新增：查询键/API/缓存和交互逻辑]
    └── paper-annotation-selection.test.ts           [新增：PDF 单页选区边界及交互源码契约]
```

前端不得将所有业务塞进 `PaperDetailPage`；它只创建 Provider、传递 PDF 事件和笔记定位动作。现有 `PaperRightPanel` 助手仍需保持挂载；把 notes 占位替换为 `PaperNotesPanel`，其他标签不变。

### Frontend API Client 接口

`clients/backend/paper-annotations.ts` 复用 `apiJson`、`expectedUserHeaders`；每一函数都显式传 `userId` 前置值和 `paperId`：

```ts
fetchPaperAnnotations(userId, paperId, { page, pageSize, query, kind }): Promise<AnnotationListResponse>
createPaperAnnotation(userId, paperId, input): Promise<AnnotationItem>
updatePaperAnnotation(userId, paperId, annotationId, input): Promise<AnnotationItem>
deletePaperAnnotation(userId, paperId, annotationId, expectedVersion): Promise<void>
```

路径参数使用 `encodeURIComponent`；搜索参数用 `URLSearchParams`；请求 `cache: 'no-store'` 并设置 `expectedUserHeaders(userId)`；不另造 fetch 封装或自定义认证头。

### Provider 和 Query Cache

- Provider 作用域限定单篇 `PaperDetailPage`，接收 `userId: string | null` 与 `paperId`。
- 笔记列表 query key：`['paper-annotations', userId, paperId, page, pageSize, query, kind]`；逐页覆盖层 query key：`['paper-annotation-overlay', userId, paperId, pageNumber]`。账号、论文、页码和筛选条件均隔离，两个 query family 不混用。
- Query 仅在登录且 userId/paperId 有效时启用。匿名用户打开笔记面板显示登录后可保存的说明与现有 `requireAuth` 入口，不请求私密 API。
- 身份变化时清理旧 identity key 下所有标注查询，清空选择/待撤销快照/保存状态；BFF 的 `expected-user-id` 负责拒绝账号切换期间在途旧请求。
- 成功 mutation 分别更新/失效当前用户和论文的列表 query 与相关页面 overlay query；服务端为唯一持久化来源。
- 最近颜色可用 localStorage，key 为 `paper-annotation-color:<userId>` 且只保存枚举；身份切换时不复用其他用户颜色。绝不保存笔记文本或锚点到 localStorage。
- Provider 对外提供 `annotationsByPage`、`createHighlight`、`createNote`、`updateAnnotation`、`deleteAnnotation`、`undoLastOperation`、`canUndo`、`recentColor`、`setRecentColor`、PDF 指纹/版本状态及目标页定位请求。

撤销只保留一项逆操作：新建→删除；编辑颜色/批注→按当前版本恢复旧值；删除→用快照重新 POST（产生新 ID）。撤销成功才清理 undo 栈并更新 Cache；失败保留可重试的撤销状态。删除快照只在内存短期保存。

## 6. PDF 选区、覆盖和定位实现

### `anchor.ts` 纯函数

提供并单测：

```ts
normalizeSelectionRects(clientRects, pageRect): AnnotationRect[]
mergeSelectionRects(rects): AnnotationRect[]
validateAnchor(anchor): boolean
selectionContext(pageText, selectedText, startHint?): { prefix: string; suffix: string }
```

所有不合法/零面积/页面外矩形都过滤；仅合并同一行且交叠/紧邻的矩形，不把跨行选区压成一个大色块。浏览器页面布局、React 和网络请求不放入该模块。

### `PdfDocumentView` / `PdfPageFrame`

- 保留现有连续渐进加载、3 页首批和每批 3 页、缩放快照及滚动锚点算法。
- `Document.onLoadSuccess` 同时回调已有页数事件和 `PDFDocumentProxy.fingerprints[0]`；更新 `PaperPdfViewer` 内当前 fingerprint，不更换加载/错误状态。
- 每个 `PdfPageFrame` 增加 `data-pdf-page-number={pageNumber}`；选择事件必须在最近 `.textLayer` 中，且 selection range 的两端与所有矩形属于同一 page frame。
- 选区坐标使用 PDF 页面 DOMRect，而非视口/屏幕坐标；Range 只活在前端事件处理过程，不进 Context 持久态或请求 JSON。
- `PdfAnnotationLayer` 以页面容器为定位基准，按归一化百分比绘制多个半透明矩形，`pointer-events: none`，不改变文本层事件、canvas、下载、阅读完成回调。
- 高亮颜色映射固定：yellow=`rgb(250 204 21 / 0.34)`、green=`rgb(74 222 128 / 0.30)`、blue=`rgb(96 165 250 / 0.30)`、pink=`rgb(244 114 182 / 0.30)`、purple=`rgb(192 132 252 / 0.30)`。其他色值不从 API/用户 CSS 透传。
- zoom/ResizeObserver 导致页面尺寸变化时因使用归一化矩形自动重绘；滚动只重新计算工具条位置，不改存储坐标。

### 工具条

仅有合法 PDF 单页文本选区时显示；包含高亮（点击主体使用最近颜色；相邻菜单改色）、批注、复制。按钮 `pointerdown` 阻止默认焦点动作，避免点击前浏览器清除 selection；操作完成或 Esc/外部点击关闭后清掉临时 SelectionState。选区工具条使用 `fixed` 或 portal，并以 selection DOMRect 算视口位置：上缘不足放到下方，左右 clamp 到 8px 内；订阅 PDF scroll root、window resize 和 `visualViewport` scroll/resize 重算。

复制只写 `selectedText` 到 Clipboard API；失败时显示可理解错误，不创建服务端记录。高亮和批注在未登录时调用 `requireAuth`，登录成功回调使用内存保留的选区快照续做；若论文/PDF 已改变或 selection 所属 frame 脱离 DOM，放弃自动续做并提示重新选择。

### PDF 指纹变化

- fingerprint 相同：直接将归一化 anchor 映射回页面。
- fingerprint 不同或当前指纹不可用：不把旧矩形盲画到新 PDF，也不删除/覆写服务端记录；笔记卡片仍可查看和编辑。
- 尝试在记录的页码 TextLayer 中做归一化空白后的精确原文匹配，并用 prefix/suffix 消歧。唯一匹配时只在当前会话重建 DOM Range 并使用新矩形作为临时 `resolvedAnchor`，不自动写回 DB。零/多匹配时标为位置待确认，保留原始笔记并提示 PDF 版本变化。
- 不跨页搜索，不自动搬动锚点到别页，不以文本模糊相似度强制高亮。

### 定位到懒加载页面

- 笔记卡片定位先切换全文模式及阅读器面板，再将目标页号交给 `PaperPdfViewer`/`PdfDocumentView`。
- `PdfDocumentView` 将连续 `renderCount` 向目标页扩展（以批次或一次扩展实现均保持既有顺序），等目标 `data-pdf-page-number` DOM 与 Page 渲染 ready 后，将容器滚动到目标页/标注 rect；设置 generation token，用户再次滚动或切换论文时取消旧定位。
- 当前结构按连续页渲染，定位至远页会同时创建此前页节点；不得为绕开这一代价在 P2 重写分页。新增定位只扩展目标页，不循环请求或提前触发阅读完成；原有真实末页可见判定继续生效。
- 定位后对目标高亮做短时 outline/透明度强调，不更改持久颜色。

## 7. 笔记面板与保存状态

### `PaperNotesPanel`

- 顶部显示当前筛选集合总数、搜索框和“全部 / 有批注 / 仅高亮”筛选。
- 通过服务端 `q/kind/page/page_size` 查询；搜索 debounce 约 250 ms，查询键包含规范化后的 query/kind。
- 空列表、首次加载、分页、请求错误分别提供明确状态和重试；不会把未登录当空列表。
- 每条卡片展示页码、选区原文、批注（存在时）、颜色、PDF 版本状态、保存状态及定位/编辑/删除入口。
- 删除先让用户确认，再用当前 `version` 删除；删除中禁用重复操作，服务失败保留原卡片。
- `canUndo` 时在笔记面板顶部/操作区域显示单步撤销入口；不引入跨设备操作历史。

### 自动保存

- 批注输入 debounce 700 ms；首次创建 note 时可立即建立 note 记录，然后延迟 PATCH 文本；或工具条中允许先输入初始文字后 POST，同一接口契约不因做法改变。
- 状态：`saved | dirty | saving | error | conflict`。用户继续输入时显示待保存；成功只把最后发送且仍为当前草稿的响应写入 Query Cache。
- 同一 annotation 同一时刻只允许一个 PATCH 在途；在途期间只保留最新草稿，前一请求完成后再提交最新值，避免两个 PATCH 携同一 `expected_version` 竞态。
- 切换标签、进入非编辑状态、组件卸载时清除 timer 并尽力 flush 最新草稿；不承诺浏览器关闭瞬间网络一定完成。
- 网络失败保留草稿在组件/Provider 内存并提供“重试”；不回滚用户输入。409 显示版本冲突，保留本地草稿并提供重新加载服务端值/复制本地内容的操作，不静默覆盖。
- 改色走同一串行版本链；更新成功使版本加一。删除前 flush 待保存编辑，若 flush 失败则不删除。

## 8. Backend 文件树与职责

```text
apps/backend/
├── app/api/paper_annotations.py                 [新增：require_user CRUD 路由和 Envelope]
├── app/models/paper_annotation.py               [新增：ORM 字段、CHECK、索引]
├── app/schemas/paper_annotation.py              [新增：创建/更新/锚点/响应 Schema]
├── app/services/library/paper_annotations.py    [新增：事务、权限域、筛选分页、版本 CAS]
├── app/main.py                                   [修改：导入并注册 router]
├── migrations/env.py                             [修改：导入模型以注册 metadata]
├── migrations/versions/031_paper_annotations.py  [新增：表、索引、约束及精确 downgrade]
└── tests/
    ├── test_paper_annotations_api.py             [新增：认证、验证、隔离、CRUD、并发版本]
    └── test_paper_annotations_migration.py        [新增：空隔离 DB upgrade/schema/downgrade]
```

遵循现有模式：API 只做 Depends/Schema/调用/`ok()`/204；Service 通过 `session_scope()` 完成事务；ORM 只放模型定义；Schema 不接受 user ID。当前 `main.py` 是显式导入/注册 Router，`migrations/env.py` 显式导入 model，按这两个位置集成。

Migration `031_paper_annotations`：upgrade 创建单表、数据库检查约束和两个复合索引；downgrade 仅删除本迁移建立的索引和表。不得修改任何历史迁移。

## 9. 预期测试契约

### Backend API/Service

使用现有 `unittest`、`TestClient`、`BACKEND_BFF_SECRET` 和标准 `x-shenzhi-user-id` 测试头；轻量请求/schema/路由测试可 mock `session_scope`/Service，真实约束和查询另用显式隔离数据库测试。至少覆盖：

- 匿名读/写均 401；缺失/错误 BFF 身份不可访问；JSON `user_id` 额外字段 422。
- `paper_id`、页码、选中文本、note 长度、kind/color、anchor 版本/边界/矩形数量验证；SQL/HTML 风险字符串按普通文本保存。
- A 用户创建后 B 用户在列表、按猜中 ID PATCH/DELETE 均不可见；A 用户另一 paper_id 也不可读取/改动。
- create/list/count/page/search/kind filter 排序稳定；搜索命中 selected_text 或 note_content，分页筛选总数一致。
- 更新必须有 expected_version；一次更新递增版本；旧版本 PATCH/DELETE 返回 409；未知/他人 ID 返回不泄露的 404。
- downgrade 只移除 `paper_annotations`，不得移除已有表。

测试名建议：

```text
test_anonymous_cannot_read_or_write_annotations
test_create_rejects_user_id_and_invalid_anchor
test_list_is_scoped_by_user_and_paper
test_search_filters_selected_text_and_note_content_before_pagination
test_patch_uses_expected_version_and_increments_it
test_delete_requires_current_version_and_ownership
test_migration_upgrade_and_downgrade_only_changes_annotation_objects
```

### Web 单测/结构检查

- `paper-annotation-anchor.test.ts` 覆盖同一行合并、跨行保留多个矩形、缩放比例、负坐标裁切、零面积丢弃、边界闭合、无效数字、context 消歧。
- `paper-annotations.test.ts` 覆盖 ID 编码、`expectedUserHeaders`、查询 key 用户隔离、CRUD query cache 更新、账号切换清理和 undo 逆向行为。
- `paper-annotation-selection.test.ts` 覆盖只能从 `[data-pdf-page-number] .textLayer` 产生选择、跨页取消、TextLayer 保留、overlay 不接收指针、工具条按钮 pointerdown 不清选区。
- 组件使用现有结构测试方式覆盖四操作入口、作者无关信息不出现、保存状态、冲突和登录门禁。

不通过未经用户批准的共享数据库做 CRUD 集成测试；允许启用的测试 DSN 必须独立于运行中的 `apps/backend/.env`。

## 10. 六个实现里程碑

每项先写能表现目标行为的测试，运行确认 RED，再写最小实现使其 GREEN；持续沿用 `superpowers:test-driven-development`。各里程碑只做必要类型、定向测试/构建检查，不做阶段性全量验收。

### P2.0 数据层与接口基础

1. 在 Backend 添加 Schema 和失败测试：边界值、拒绝 user_id、固定颜色和 anchor 校验。
2. 添加 Model、031 migration、env 导入；Schema test 先 RED 后 GREEN；在空的本机隔离 `_migration_test` DB 验证 upgrade/schema/downgrade。
3. 添加 Service/API；以 BFF 测试身份验证匿名拒绝、用户/论文隔离、过滤分页、CAS 冲突。
4. 注册 `main.py` router；建立 Web DTO/API Client 和 query key 测试。
5. 检查 `uv run python -m compileall app` 与定向 Backend unittest；`pnpm exec tsc --noEmit` 和 API Client 定向测试。

交付：登录用户隔离的分页 CRUD/API 客户端，数据没有写入任何非隔离 DB。

### P2.1 PDF 单页选择与工具条

1. 先为 `anchor.ts` 写纯坐标归一化失败用例，验证跨行、多矩形和非法几何。
2. 接出 PDF.js fingerprint 和 page number；只从同一页 TextLayer Selection 建状态。
3. 实现边缘避让、滚动/视口重算、Esc/外部关闭；确保 pointerdown 保持原 Selection。
4. 接入复制、高亮入口、批注入口和匿名登录门禁；暂时用后端创建/更新契约。

交付：PDF 正文可选择，普通网页/跨页不弹工具条；复制只用 Clipboard、不创建笔记。

### P2.2 持久化高亮、颜色与撤销

1. 接入 Provider/Query Cache，身份和 PDF 变化时清理临时选择。
2. 创建高亮记录并把 anchor overlay 到相应页；只接受固定五色。
3. 颜色 picker 修改颜色；清除/修改/创建后维护单步逆操作及服务端版本。
4. 验证页面缩放/重排时用归一化坐标重绘且可文本选择。

交付：创建/改色/删除/撤销/刷新恢复高亮。

### P2.3 批注和笔记管理

1. 批注入口创建 `kind=note` 原文锚定记录并切换“笔记”标签。
2. 新建 notes 列表/卡片/编辑器，接 GET 页码/计数/搜索/分类。
3. 加 700 ms 串行自动保存、保存状态、重试、409 保留草稿。
4. 做编辑、颜色、搜索（原文+批注）、全部/有批注/仅高亮、删除和撤销。
5. 验证账号切换、匿名门禁、删除时待保存 flush。

交付：登录用户可以管理本篇标注，长列表搜索在服务端分页前过滤。

### P2.4 原文定位与 PDF 恢复

1. 从卡片切换全文/阅读器面板，按 `page_number` 扩展渐进渲染到目标页。
2. 等待目标页 Page ready 后滚动到矩形并短暂强调；取消过期定位任务。
3. 指纹相同恢复旧坐标；指纹不同按原文+prefix/suffix 做唯一匹配并仅临时重定位。
4. 零/多候选时保留记录并显示版本变化提示，不绘制错位高亮或更新 DB。
5. 回归既有 PDF 缩放、滚动锚点和末页阅读完成逻辑。

交付：重开论文恢复可靠标注；不可靠版本变更不会毁掉用户记录。

### P2.5 集成与开发记录

1. 检查全树职责与移除重复状态。
2. 更新记录 `docs/dev/records/knowledge/P2-paper-reading-development-2026-12-02.md`，写明完成项、文件、migration/API、验证、未联调功能、环境阻塞和 P3 注意项。
3. 执行本阶段必要的前后端定向检查与构建；不运行全套浏览器矩阵/压力验收。
4. 单独提交：`feat: implement PDF annotations and paper notes`。

完成提交后仍不创建 PR、不合并 `dev`、不推送远程，除非用户另行明确要求。全局质量验收留待 P1～P4 全完成后。

## 11. 分阶段文件修改清单

| 文件 | 计划修改 |
|---|---|
| `apps/web/features/papers/[id]/PaperDetailPage.tsx` | 登录身份与 Provider 范围、笔记面板/定位接线；保留阅读历史、助手、模式状态 |
| `apps/web/features/papers/[id]/components/paper-pdf-viewer.tsx` | 接 PDF fingerprint、selection toolbar、定位目标页，不改下载/阅读进度 |
| `apps/web/features/papers/[id]/components/pdf-document-view.tsx` | page number、PDFDocumentProxy 指纹、selection/layer、目标页渐进扩展；原分页规则不换 |
| `apps/web/features/papers/[id]/components/right-panel.tsx` | notes placeholder 替换真实面板；保持四标签和 Assistant 挂载 |
| `apps/web/styles/globals.css` | 仅当组件局部样式不足时添加 `.pdf-annotation-layer`/toolbar 相关规则，不修改全局布局 |
| `apps/web/clients/backend/paper-annotations.ts` | 新增统一 `/api/v1` API Client |
| `apps/web/features/papers/[id]/annotations/**` | 新增类型、锚点/颜色纯逻辑、Provider、工具条、层和笔记面板子组件 |
| `apps/web/tests/knowledge/paper-annotation-*.test.ts` | 新增定向前端检查 |
| `apps/backend/app/api/paper_annotations.py` | 新增需登录的 HTTP 层 |
| `apps/backend/app/models/paper_annotation.py` | 新增数据表模型 |
| `apps/backend/app/schemas/paper_annotation.py` | 新增严格请求和响应结构 |
| `apps/backend/app/services/library/paper_annotations.py` | 新增 user/paper 限定事务、查询、版本控制 |
| `apps/backend/app/main.py` | 注册新 router |
| `apps/backend/migrations/env.py` | 导入新增 ORM model 到 metadata |
| `apps/backend/migrations/versions/031_paper_annotations.py` | 新迁移，父 revision 为 030 merge |
| `apps/backend/tests/test_paper_annotations_api.py` | 新增身份/隔离/Schema/版本 API 测试 |
| `apps/backend/tests/test_paper_annotations_migration.py` | 新增仅针对显式空隔离 DB 的迁移测试 |
| `docs/dev/records/knowledge/P2-paper-reading-development-2026-12-02.md` | P2 实现完成后才新增的交付记录，不属于本规划提交 |

不修改：Agent、推荐、Knowledge 契约、阅读历史业务、点赞/收藏、Better Auth、PDF 代理、历史迁移、外部 PDF 源或依赖锁文件。

## 12. 风险与处理

| 风险 | 处理决定 |
|---|---|
| 浏览器选区对应多 TextLayer span/多行 | 逐行 Range rect 归一化；只合并同一行重叠区域，保存多个矩形 |
| 选择非 PDF 文本、跨页或点击菜单时 selection 消失 | 限定最近 `.textLayer`/单页；按钮 pointerdown preventDefault；执行后清理 |
| 页面缩放、窗口变化使高亮偏移 | 使用页面归一化坐标；滚动只用于临时 UI 定位 |
| PDF 指纹变化造成错误覆盖 | 精确文本/context 唯一才会话内重锚；否则隐藏 stale highlight 并保留笔记 |
| 长论文跳到远页须创建中间页 DOM | 沿用连续渲染并扩到目标页；记录当前架构内的成本，不重写虚拟化 |
| 自动保存请求乱序或覆盖新输入 | 同一记录串行 CAS，队列仅保留最后草稿，409 保留本地内容 |
| 账号切换旧响应污染 | query key 含 userId、请求带 expected-user-id、切换时清旧缓存和局部状态 |
| 误把迁移跑到开发/共享库 | 只允许显式本机 `_migration_test` DSN，先核空库；绝不自动调用 `.env` 目标 |
| BFF/Agent 健康不等于 Knowledge PDF 能用 | 标注功能以现有 PDF 代理可用为前置；外部 Knowledge 联调不可用时记录阻塞，不伪报验收 |

## 13. P3/P4 接续约定

- P3 可以在统一 SelectionToolbar 追加“问 AI”“翻译”，但其请求协议、用户许可和 Agent 调用仍由 P3 单独规划；P2 不提前连接 Agent。
- P3 引用格式工具独立于当前引用入口；P1 入口只跳到 DOI/引用元信息。
- P4 专注阅读和音频不得由 P2 高亮/笔记状态隐式驱动。
- P2 产生的锚点版本字段固定为 1；如果后续需引入页面文本哈希或新的 selector 形式，升级 anchor version 并保留旧版读取能力，不原位改变解释。

## 14. 开始 P2 前的确认清单

实现前再次核对：

1. 当前分支仍为 `feat/paper-reading-iteration`；本规划所在的文档提交与后续 P2 代码提交分开。
2. `030_merge_billing_message` 仍是 migration 唯一头；若远端新迁移已合入，重新计算 031 down_revision，不改写历史文件。
3. 真实 P2 迁移测试只读取显式的 `SHENZHI_PAPER_ANNOTATION_MIGRATION_TEST_URL`；环境变量缺失时 skip，绝不回退 `.env` 或 `CHAT_DATABASE_URL`。测试辅助代码先限制 loopback 主机及 `_migration_test` 数据库名后缀，再通过仅含该显式 DSN 的子进程环境启动 Alembic，并在执行前确认目标数据库无用户表（包括 `alembic_version`）。这些保护只适用于 P2 opt-in migration test，不改变通用 `migrations/env.py` 的常规开发者 migration 约定。
4. 当前 `react-pdf`/PDF.js 版本仍支持获取 fingerprints 与 Page `inputRef`；API 有变时以安装类型为准。
5. Knowledge PDF 代理有可读 PDF 时才做浏览器级标注交互；否则纯几何、API 与组件定向检查仍可完成，真实 PDF 验证记为环境阻塞。
6. 用户只授权本规划中写明的本地隔离迁移、代码与本地提交；不自动合并 `dev`、创建 PR、推送或运行真实模型调用。

---

## 开发者执行顺序摘要

```text
P2.0 CRUD/迁移/API
  → P2.1 单页选择/工具条
  → P2.2 高亮/颜色/撤销
  → P2.3 批注/自动保存/搜索筛选
  → P2.4 指纹恢复/原文定位
  → P2.5 记录/必要定向检查/独立提交
```

**本规划阶段结束后停止，等待用户发出 P2 实际开发指令。**
