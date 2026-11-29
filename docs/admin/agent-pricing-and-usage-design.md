# Admin 只读 Token 用量与静态参考花销设计

本文描述 Admin 控制台「用量与花销（`#/agent/usage`）」模块的当前实现与口径约定。该模块严格沿用只读管理边界：仅提供纯只读 `GET` 接口、仅读取随包静态价格快照 `apps/backend/app/data/model_metadata.json` 与现有 `agent_usage_projections` 表，**不新增数据库表或 Alembic 迁移，不发起任何公网 HTTP 抓取，不维护进程内可变价格缓存，也不新增任何 `POST` 刷新接口**。

## 1. 架构与只读边界

- **前端入口**：`apps/admin/src/features/agent/AgentUsagePanel.tsx`（挂载于 `#/agent/usage`），通过同源代理请求 Backend `/api/v1/admin-console/agent/usage/*`。
- **Backend 接口**：`apps/backend/app/api/agent_management.py` 新增两条纯 `GET` 端点（复用现有 `require_admin` 鉴权与 `Cache-Control: no-store` 响应头）：
  - `GET /api/v1/admin-console/agent/usage/summary`：返回时间窗总量 KPI、按上海时区自然日聚合的趋势序列，以及按模型 / 供应商 / 用途维度的消费构成。
  - `GET /api/v1/admin-console/agent/usage/users`：按 `owner_id` 聚合用户 Token 与参考花销，关联 `agent_owner_entitlements.plan_id` 及用户信息，支持 `search`、`sort_by`（`estimated_cost_cny` / `total_tokens` / `calls`）、`order` 与分页。
- **核心聚合与核价服务**：
  - `apps/backend/app/services/agent_usage_cost.py`：只读查询 `agent_usage_projections`，仅统计 `capability_identity.kind == 'model'` 的模型调用记录。
  - `apps/backend/app/services/model_metadata.py`：加载随包 `apps/backend/app/data/model_metadata.json`，提供静态档位匹配（`match_price_tier`）与人民币折算（`estimate_call_cost_cny`）。

## 2. 查询参数与默认配置

### 2.1 时间窗校验
- `from_at` / `to_at` 必须为带时区的 ISO 8601 时间（无时区返回 `422 TIMEZONE_REQUIRED`）。
- 缺省为最近 7 天（UTC）；要求 `from_at < to_at` 且跨度不超过 31 天（超限返回 `422 TIME_WINDOW_INVALID`）。

### 2.2 试算参数与环境变量默认值
接口支持通过查询参数覆盖试算口径（用于只读对比，不落库）：

| 查询参数 | 环境变量默认值 | 说明 |
| --- | --- | --- |
| `price_mode` | `ADMIN_USAGE_DEFAULT_PRICE_MODE`（默认 `member`） | `member`（会员价优先）或 `standard`（标准价优先） |
| `usd_to_cny` | `ADMIN_USAGE_USD_TO_CNY`（默认 `7.2`） | 美元单价折算人民币汇率，取值范围 `(0, 1000]` |
| `provider_groups` | `ADMIN_USAGE_PROVIDER_GROUPS`（默认空） | 逗号分隔的 `provider_id:group_name` 映射（如 `openlux:default`） |
| `provider_id` / `model_id` / `purpose` | 无 | 可选过滤条件；`purpose` 仅允许 `main` 或 `summary` |

## 3. 核价口径与安全约束

### 3.1 档位匹配 Fail-Closed 原则
`match_price_tier()` 在筛选价格档位时遵循 **Fail-Closed**：只要存在显式约束条件且无任何档位命中，**必须返回 `None`（按缺价处理，折算为 `¥0`），绝不静默回退到 `tiers[0]`**：
1. **渠道分组（`provider_group`）**：当调用方指定了 `provider_group` 但静态快照中无匹配 `label` 时返回 `None`。
2. **会员 / 标准价模式（`price_mode`）**：当模型存在 ` · 会员价` / ` · 标准价` 后缀档位，但目标模式无命中项时返回 `None`。
3. **分时电价 / 高峰空闲（`schedule`）**：按上海时区判断工作日高峰（`09:00–12:00`、`14:00–18:00`）与其余空闲时段；若声明了 `schedule` 但未命中对应关键词返回 `None`。
4. **输入 Token 阶梯（`input_min_tokens` / `input_max_tokens`）**：若 `prompt_tokens` 未落入任何区间（例如超出最大上界或落入区间缺口），返回 `None`。

### 3.2 `usage_status` 与 `priced` 解耦
- 仅 `usage_status in ('measured', 'partial')` 的调用纳入有效 Token 统计并参与核价：
  - 命中价格档位：`priced=True`，按 `(prompt_tokens * input + completion_tokens * output) / 1_000_000` 折算为 `CNY`（暂不扣除缓存命中折扣）。
  - 未命中档位或静态快照无价格：`priced=False`，费用计 `¥0`，计入 `unpriced_calls`，并将模型加入 `pricing_basis.unpriced_models`。
- `usage_status == 'unknown'`（及其他非 `measured`/`partial` 状态）的调用：
  - 不计入 `prompt_tokens` / `completion_tokens`，**不参与核价**，不计入 `unpriced_calls`，单独统计在 `unknown_calls` 中。
  - 若某个模型在时间窗内只有 `unknown` 调用，其 `by_model[].priced` 为 `False`，避免被误报为“已按 ¥0 核价”。

## 4. 价格快照维护与后续演进

- 当前价格基准完全以仓库随包的 `apps/backend/app/data/model_metadata.json` 为准，变更通过代码评审与常规发布流程更新，确保 Admin 后端零外网依赖、审计边界清晰。
- 若未来需要支持供应商价格在线同步，应在独立评估外网出站安全、SSRF 防护与持久化存储后再立项，不在当前只读目录范围内引入进程内抓取。
