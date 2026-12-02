# Admin Token 用量、参考花销与在线定价刷新设计

本文描述 Admin 控制台「用量与花销（`#/agent/usage`）」与「模型展示资料及在线定价刷新」的当前实现与口径约定。该模块以 **0 新建数据库表、0 Alembic 迁移、不改动 Agent 运行与计量契约** 的轻量方式交付：浏览查询（`GET`）严格非阻塞读取本地缓存或随包快照，在线定价同步通过显式 `POST /api/v1/admin-console/agent/model-metadata/refresh` 按需触发并具备完整容错回退。

## 1. 架构与接口边界

- **前端入口**：
  - `apps/admin/src/features/agent/AgentUsagePanel.tsx`（挂载于 `#/agent/usage`）：支持「同步在线价格」手动触发与实时试算参数调整。
  - `apps/admin/src/features/agent/AgentManagement.tsx`：在供应商与模型目录及模型详情抽屉中展示资料来源状态徽章（`在线缓存` / `过期缓存` / `静态快照`）与按需刷新入口。
- **Backend 接口**（前缀 `/api/v1/admin-console/agent`，统一携带 `Cache-Control: no-store`）：
  - `GET /model-metadata` & `GET /model-metadata/{model_id:path}`（`require_admin`）：纯本地读取内存缓存与 `apps/backend/app/data/model_metadata.json` 合并视图，**绝不在 `GET` 中发起外网请求**。
  - `POST /model-metadata/refresh`（`require_admin_write`）：显式触发全部或指定 `provider_id` 供应商在线价格刷新；单个供应商失败时仅在该供应商状态中标记 `failed` 并自动保留旧缓存/静态快照，绝不返回 500/503 打断管理台。
  - `GET /usage/summary`（`require_admin`）：返回时间窗总量 KPI、按上海时区自然日聚合的趋势序列，以及按模型 / 供应商 / 用途维度的消费构成。
  - `GET /usage/users`（`require_admin`）：按 `owner_id` 聚合用户 Token 与参考花销，关联 `agent_owner_entitlements.plan_id` 及用户信息，支持 `search`、`sort_by`、`order` 与分页。
- **核心适配器与服务**：
  - `apps/backend/app/integrations/model_metadata.py`：内置白名单适配器（`autodl` 与 `openlux`），禁用环境变量代理（`trust_env=False`）和重定向（`follow_redirects=False`），严格限时（连接 5s / 读取 10s）与单次瞬态重试（429/5xx/超时）。
    - `autodl`：支持 `page_size=100` 自动翻页拉全（上限 10 页），单行异常隔离跳过。
    - `openlux`（NewAPI 兼容）：支持 `/api/pricing_new` 失败后回退 `/api/pricing`，对存在 `group_model_ratio` 覆写的特定分组单独隔离跳过，避免拖垮整批模型。
  - `apps/backend/app/services/model_metadata.py`：按供应商维护 `asyncio.Lock` 并发去重、TTL 过期判断（`live` / `stale` / `snapshot`）与最短刷新冷却间隔；优先合并在线缓存与 `model_metadata.json` 中的中文说明/文档链接，提供 `match_price_tier` 与 `estimate_call_cost_cny`。
  - `apps/backend/app/services/agent_usage_cost.py`：只读查询 `agent_usage_projections`（仅统计 `capability_identity.kind == 'model'`），自动优先使用在线刷新缓存单价（未刷新或失败时无缝回退静态快照）。

## 2. 查询参数与默认配置

### 2.1 时间窗校验
- `from_at` / `to_at` 必须为带时区的 ISO 8601 时间（无时区返回 `422 TIMEZONE_REQUIRED`）。
- 缺省为最近 7 天（UTC）；要求 `from_at < to_at` 且跨度不超过 31 天（超限返回 `422 TIME_WINDOW_INVALID`）。

### 2.2 试算参数与环境变量默认值
接口支持通过查询参数覆盖试算口径（用于只读对比，不落库）：

| 查询参数 / 配置项 | 环境变量默认值 | 说明 |
| --- | --- | --- |
| 在线缓存有效期 | `ADMIN_MODEL_METADATA_TTL_SECONDS`（默认 `21600`） | 内存缓存有效秒数（范围 `60–604800`），超期后标记 `stale` |
| 刷新冷却间隔 | `ADMIN_MODEL_METADATA_MIN_REFRESH_INTERVAL_SECONDS`（默认 `10`） | 同供应商最短连续刷新间隔秒数（范围 `0–3600`），冷却期内返回 `cached` |
| `price_mode` | `ADMIN_USAGE_DEFAULT_PRICE_MODE`（默认 `member`） | `member`（会员价优先）或 `standard`（标准价优先） |
| `usd_to_cny` | `ADMIN_USAGE_USD_TO_CNY`（默认 `7.2`） | 美元单价折算人民币汇率，取值范围 `(0, 1000]` |
| `provider_groups` | `ADMIN_USAGE_PROVIDER_GROUPS`（默认空） | 逗号分隔的 `provider_id:group_name` 映射（如 `openlux:Self-Deployed-2`）；多渠道模型未指定唯一分组时 fail-closed 按未核价处理 |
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

## 4. 价格基准回退与安全原则

- 随包 `apps/backend/app/data/model_metadata.json` 始终作为静态基线与未接入在线抓取供应商（如 `dashscope`、`zhipu`、`deepseek`）的兜底数据源。
- 在线刷新仅允许访问后端白名单内置地址，不接收前端传入 URL，且刷新失败或格式校验不通过时绝不污染现有有效缓存，保证管理看板与用量统计在断网或上游波动时依然可用。
