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
