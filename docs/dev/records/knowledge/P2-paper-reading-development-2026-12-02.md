# P2 论文标注与笔记开发记录

## 当前状态

P2 开发位于 `feat/paper-reading-iteration` 工作区，尚未提交或推送。已接入 Backend `paper_annotations` Schema、ORM、031 迁移、CRUD/逐页覆盖层 API、Web 客户端、PDF 选区工具条、高亮覆盖层与笔记面板。此记录会在最终核验后更新为完整交付记录。

## 数据契约

- 私有数据按 `user_id + paper_id` 限定。笔记列表支持分页、文本搜索和类型筛选；PDF 覆盖层按页独立查询。
- PATCH/DELETE 使用 `expected_version`，版本冲突为 HTTP 409、整数 code `20008`。
- 锚点尺寸取 PDF.js `getViewport({ scale: 1 })`，矩形采用归一化页面坐标。
- PDF 指纹不同或未知时隐藏旧坐标；原文在记录页唯一精确匹配时只在当前会话恢复覆盖，不自动修改服务端锚点。

## 已执行检查

- Backend 定向 unittest：12 项运行，11 项通过，迁移集成 1 项因未配置隔离目标而跳过。
- Web `pnpm run typecheck`：通过。
- Web `pnpm test`：513 项通过、0 失败；覆盖现有前端回归与新增锚点几何测试。
- Web `pnpm run build`：通过，论文详情页及 API 转发路由进入生产构建。
- Web `pnpm run lint`：通过，保留 `lib/use-popover-placement.ts` 的既有一条 Hook 依赖 warning。
- `git diff --check`：通过。

## 尚需核验或修复

- 隔离空 `_migration_test` PostgreSQL 未配置，031 upgrade/schema/downgrade 未执行；不能用当前开发数据库代替。
- Knowledge PDF 真实资源、浏览器选区/自动保存/跳页交互尚未端到端验收。
- Web 锚点和查询缓存的定向测试、自动保存冲突恢复与身份切换回归仍需补齐。
- 不涉及 Agent、真实模型调用、P3 引用导出或 P4 音频。

## P3 收尾补充（2026-12-02）

在 `feat/paper-reading-iteration`（工作基线 `a1df6bf`）继续完成以下 P2 遗留；改动留在工作区，未提交或推送：

- R01：删除撤销时只构造创建契约字段，并经 Provider 创建，保持撤销栈和缓存刷新一致。
- R02：笔记文本、改色和删除串入单一执行队列；编辑中只读取最新草稿，PATCH 成功后使用新版本继续，409 保留本地草稿并要求用户选择载入服务端内容。
- R03：普通创建、登录后创建及删除撤销恢复均经 Provider 统一处理。
- R04：锚点恢复按空白规范化并映射回 TextLayer 原始 Text 节点；只接受唯一匹配，不自动改写服务端锚点。
- R05：定位等目标页进入渲染范围并等待对应 TextLayer 就绪后使用 `requestAnimationFrame` 测量/滚动，完成后清理定位请求；固定延迟只用于扩展渲染页数，不作为页面就绪判断。
- R06：PATCH 缺省 color 仍合法，显式 `color: null` 拒绝，`note_content: null` 仍可清空批注。

本轮未运行隔离 PostgreSQL 迁移、真实 PDF 浏览器验收或 P2 全量回归。Backend P2 Schema/API 检查需在最终 P4.5 集中回归时复核。
