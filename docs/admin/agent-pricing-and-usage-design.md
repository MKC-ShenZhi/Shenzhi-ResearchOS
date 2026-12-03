# Admin Token 用量统计与模型展示资料设计

本文描述 Admin 控制台「Token 用量（`#/agent/usage`）」与「模型展示资料（静态快照）」的当前实现与口径约定。该模块以 **0 新建数据库表、0 Alembic 迁移、0 外部网络请求、不改动 Agent 运行与计量契约** 的轻量方式交付：模型展示资料严格非阻塞读取随包静态快照 `apps/backend/app/data/model_metadata.json`，用量统计仅聚合 Token 与调用次数（不包含花销核算）。

## 1. 架构与接口边界

- **前端入口**：
  - `apps/admin/src/features/agent/AgentUsagePanel.tsx`（挂载于 `#/agent/usage`）：展示 Token 用量趋势、按模型/供应商/用途维度的用量构成，以及用户 Token 用量排行。
  - `apps/admin/src/features/agent/AgentManagement.tsx`：在模型详情抽屉中展示随包静态资料与核验时间。
- **Backend 接口**（前缀 `/api/v1/admin-console/agent`，统一携带 `Cache-Control: no-store`）：
  - `GET /model-metadata` & `GET /model-metadata/{model_id:path}`（`require_admin`）：纯本地读取随包 `apps/backend/app/data/model_metadata.json`。
  - `GET /usage/summary`（`require_admin`）：返回时间窗总量 KPI、按上海时区自然日聚合的趋势序列，以及按模型 / 供应商 / 用途维度的 Token 用量构成。
  - `GET /usage/users`（`require_admin`）：按 `owner_id` 聚合用户 Token 用量排行，关联 `agent_owner_entitlements.plan_id` 及用户信息，支持 `search`、`sort_by`（`total_tokens` / `calls`）、`order` 与分页。
- **核心服务**：
  - `apps/backend/app/services/model_metadata.py`：读取静态快照 `model_metadata.json`，仅提供模型展示资料查询。
  - `apps/backend/app/services/agent_usage.py`：只读查询 `agent_usage_projections`（仅统计 `capability_identity.kind == 'model'`），聚合 Token 与调用次数。

## 2. 查询参数与统计口径

### 2.1 时间窗与过滤参数
- `from_at` / `to_at` 必须为带时区的 ISO 8601 时间（无时区返回 `422 TIMEZONE_REQUIRED`）。
- 缺省为最近 7 天（UTC）；要求 `from_at < to_at` 且跨度不超过 31 天（超限返回 `422 TIME_WINDOW_INVALID`）。
- 可选过滤条件：`provider_id`、`model_id`、`purpose`（仅允许 `main` 或 `summary`）。

### 2.2 `usage_status` 统计口径
- 仅 `usage_status in ('measured', 'partial')` 的调用纳入 `prompt_tokens` / `completion_tokens` / `total_tokens` 统计。
- `usage_status in ('unknown', 'estimated')`（及其他非 `measured`/`partial` 状态）的调用：
  - 不计入 `prompt_tokens` / `completion_tokens` / `total_tokens`。
  - 计入总调用次数 `calls`，并分别统计在 `unknown_calls` 与 `estimated_calls` 中。

## 3. 模型展示资料维护约定

- 已移除在线自动刷新与内存缓存逻辑，模型介绍、文档链接与参考价目表统一以随包 `apps/backend/app/data/model_metadata.json` 作为静态展示基准，保证管理看板在任何网络环境下稳定、零外网依赖运行。
