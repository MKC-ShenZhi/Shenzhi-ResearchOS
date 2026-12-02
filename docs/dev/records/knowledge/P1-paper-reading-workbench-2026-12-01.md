# P1 论文阅读工作台开发记录

- 记录日期：2026-12-02
- 原始布局开发日期：2026-12-01
- 仓库：`D:\工作台\深知-shenzhi\shenzhi`
- 开发分支：`feat/paper-reading-iteration`
- 本轮开始前的 dev 基线：`f35e69e99e85a41910ecae7f9c9a132276a6dc22`
- 本轮开始前的当前提交：`a84b3081b2aab42c5be31c585c63c68ffcbe8125`
- 本轮开始前分支关系：Ahead 1、Behind 0；该提交与 `origin/feat/paper-reading-iteration` 一致，已推送；尚未合并 dev，未创建 PR。
- P1 收尾提交：见本记录对应 Git 提交。

## 1. P1 范围和状态

P1 的论文阅读工作区布局和基础功能已在原始开发中完成。2026-12-02 本轮补齐三项收尾：独立论文分享、作者头像占位，以及跳转到论文信息中 DOI/引用区域的入口。没有重新设计已完成的阅读布局、四标签、助手保活、PDF 阅读器或响应式行为。

本记录分开描述原始开发时的验证和本轮新验证。原始测试及六种视口浏览器检查只代表当时的记录，不表示本轮再次执行。

## 2. P1 原始工作区实现

原始布局开发完成的内容：

- 阅读区提供摘要/全文切换；全文首次进入时延迟加载。
- 论文信息、助手、笔记和相关四个侧栏标签；助手切换标签时保持挂载。
- 摘要与论文信息面板复用作者列表；默认显示 6 位作者，支持展开和收起。
- 复用已有 PDF 阅读器、下载/缩放操作、阅读历史和末页完成状态。
- 窄屏阅读工具区和移动端单面板行为沿用原有工作台机制。
- 摘要、信息侧栏和互动操作使用现有知识论文数据及点赞/收藏能力。

原始开发记录中的修改文件：

- `apps/web/features/papers/[id]/PaperDetailPage.tsx`
- `apps/web/features/papers/[id]/components/paper-abstract-view.tsx`
- `apps/web/features/papers/[id]/components/right-panel.tsx`
- `apps/web/styles/globals.css`（论文阅读器相关规则）
- 新增 `apps/web/features/papers/[id]/components/paper-authors.tsx`
- 新增 `apps/web/features/papers/[id]/components/paper-info-panel.tsx`
- 新增 `apps/web/tests/knowledge/paper-reader-layout.test.ts`

## 3. 本轮 P1 收尾

### 分享

- 新增 `apps/web/features/papers/[id]/components/paper-share-button.tsx`。
- 优先调用浏览器 `navigator.share`；浏览器不提供该 API 时使用 Clipboard API。
- 分享链接由 `paperHref(paper.id)` 构造，只包含规范论文路径，不继承 `returnTo`、搜索来源或临时导航参数。
- 用户取消原生分享时静默结束；分享或复制失败时通过可访问错误提示说明如何处理。
- 按钮由论文详情顶栏渲染，因此摘要和全文模式都能使用；没有改动点赞和收藏逻辑。

### 作者头像

- 更新 `paper-authors.tsx`，逐位作者显示圆形头像；组件可消费带真实头像 URL 的作者对象，没有头像时显示姓名首字。
- 当前 `KnowledgePaperDetail.authors` 契约仍为 `string[]`，没有头像、机构或个人主页字段，因此目前页面使用姓名首字占位。没有推测或伪造作者信息，也没有改动上游知识契约。
- 保留默认展示 6 位作者、展开/收起和无作者提示；作者列表可换行。

### 引用入口

- 论文顶栏增加“引用信息”入口，在摘要和全文模式都可使用。
- 点击后切换右侧栏到“论文信息”；窄屏同时切换到工具面板，并滚动至“标识与引用”区域。
- 即使 DOI 和引用统计都缺失，也保留定位区域并显示“引用信息暂不可用”。
- 没有实现 BibTeX、格式转换、下载或完整引用复制。

## 4. 文件范围

本轮新增或修改：

- 新增 `apps/web/features/papers/[id]/components/paper-share-button.tsx`
- 修改 `apps/web/features/papers/[id]/components/paper-authors.tsx`
- 修改 `apps/web/features/papers/[id]/components/paper-info-panel.tsx`
- 修改 `apps/web/features/papers/[id]/components/right-panel.tsx`
- 修改 `apps/web/features/papers/[id]/PaperDetailPage.tsx`
- 修改 `apps/web/tests/knowledge/paper-reader-layout.test.ts`
- 更新本开发记录

没有修改后端 API、数据库、PDF 渲染/分页算法、Knowledge 数据契约、Agent、推荐、论文点赞收藏业务或依赖。

## 5. 检查结果

### 2026-12-02 本轮新执行

- `pnpm run typecheck`：通过。
- 定向 ESLint：本轮 6 个改动前端/测试文件通过，无 warning。
- `pnpm exec tsc -p tsconfig.test.json`：通过。
- `node --test --test-name-pattern='论文分享|作者头像|引用入口' .next/test-output/tests/knowledge/paper-reader-layout.test.js`：3 passed、0 failed。
- `git diff --check`：通过。

以上为针对本轮改动的类型与定向结构检查；本轮没有重新执行全量前端测试、浏览器矩阵、真实设备检查或外部服务真实联调。

### 2026-12-01 原始开发记录（历史结果）

原记录报告 `pnpm test` 508 passed、`pnpm run typecheck` 通过、`pnpm run lint` 通过并有一条既有 Hook 依赖 warning；另记录了六种模拟视口及页面交互检查。这些是原始工作区开发时的历史结果，不代表 2026-12-02 本轮重跑。

## 6. 外部数据与未覆盖范围

- Knowledge 作者详情只提供姓名数组；头像、机构、机构 Logo 和个人主页资料目前都没有上游字段。若未来要显示这些资料，应先由数据拥有方提供契约，不得根据姓名推断。
- 原始开发记录中，PDF 资源服务因缺少 `KNOWLEDGE_BASE_API_URL` 未完成真实 PDF 加载/代理验证；Agent 服务当时未运行。该记录未声称真实 PDF 或实时 Agent 对话通过。
- 本轮任务未要求也未执行真实 PDF、Agent、模型调用、真实设备截图或全局质量验收。
- P2 及之后的标注/笔记、引用导出、翻译、专注阅读和音频仍按阶段规划推进。

## 7. P1 最终状态

**P1 功能开发基本完成。**阅读工作区及本轮分享、作者头像占位、引用信息定位入口已实现，本轮基础类型与定向检查通过。外部服务真实联调和全局质量验收按项目策略留待 P1～P4 阶段全部完成后统一处理。
