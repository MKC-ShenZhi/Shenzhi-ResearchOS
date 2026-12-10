# 套餐与统一权益管理系统改进设计方案

> **概述与目标**：在保持现有固定三档（`basic` / `pro` / `research`）与不可变 Policy 安全底座的前提下，将套餐管理升格为全平台唯一的**统一权益管理系统（Single Source of Truth）**——统一收敛「管理员赠予」与「用户自主购买」两类受信任写入，将**模型与 Skill 权限、平台功能开关、配额规则、多周期定价、展示文案**全面迁移为后台可视化可配，通过稳定数据结构向 Web（重点落地个人设置页）、Agent 及未来新业务模块提供统一权益输出，并确保更新过程**绝对不打断用户正在进行的思考任务**。

---

## 一、现状与核心痛点

当前仓库的套餐、权益与计费链路已形成底层闭环（Backend 权益引擎 + Admin 控制台 + Web 订阅页），但日常运营与多端消费仍存在以下 6 项痛点：

| 痛点维度 | 现状与代码位置 | 带来的问题 |
| --- | --- | --- |
| **1. 无法可视化编辑发布** | `apps/backend/app/services/agent_entitlements/plans.py`、`apps/admin/src/features/PlansPage.tsx` | 每次调整套餐额度或能力，必须线下运行 CLI 脚本生成三档 JSON 发布包，再到后台上传并填写两组审批引用，运维门槛高、容易出错。 |
| **2. 模型与 Skill 权限粗放** | `plans.py`、`apps/backend/app/services/agent_entitlements/admin.py` | 三档默认共享所有已启用模型；`deep_research` 权限在预览视图中甚至硬编码按 `plan_id == 'research'` 判断，无法灵活按档位控制新模型、新 Skill 或平台新功能灰度。 |
| **3. 价格、周期与文案写死** | `apps/backend/app/services/billing/catalog.py`、`apps/web/features/settings/components/subscription/subscription-panel.tsx` | 价格硬编码为单月测试价（`Pro ¥19.9`、`Research ¥49.9`），不支持季付/年付等 SKU；中英文名称、简介与权益亮点写死在前端组件；后台无商品配置与订单查询入口。 |
| **4. 配额维度单一** | `plans.py`、`apps/backend/app/services/agent_entitlements/policy.py` | 底层 `EntitlementRule` 引擎虽支持按能力 ID 与多时间窗限额，但上层固定只生成 1 条全局 `daily-tokens` 规则，无法对 Deep Research 等高耗时 Skill 设置每日或每月调用次数上限。 |
| **5. 存量用户升级割裂** | `apps/backend/app/services/agent_entitlements/lifecycle.py`、`assignment.py` | 发布新 `policy_revision` 后，存量用户不会自动追平新版本（例如新增模型用不到）；管理员手动批量重分配时，遇到运行中任务会直接触发 `ACTIVE_GRANTS_REQUIRE_DRAIN` 阻塞失败。 |
| **6. 权益读口割裂、存在对齐隐患** | `subscription-panel.tsx`、`apps/web/clients/backend/entitlements.ts` | Web 设置页需分别调用 `/api/v1/billing/subscription`、`/api/v2/agent/entitlements`（非标准信封）与前端硬编码文案/权限判断，缺乏统一权益输出契约，未来新增 Web/Agent 功能时各端难以同步对齐。 |

---

## 二、总体架构与核心设计原则（为什么这么改）

```mermaid
flowchart TB
    subgraph IN["受信任写入源（仅此两类业务模块可修改用户权益）"]
        A1["管理员赠予 / 调整<br/>Admin 后台（选人 · 套餐 · 1~12月 · 停复）"]
        A2["用户自主购买<br/>Billing 支付履约（购买 · 续费 · 升档）"]
    end

    subgraph HUB["统一权益管理系统（单一事实源 DB）"]
        B1["套餐权益定义（Admin 维护）<br/>Models · Business Skills · 平台 Features · 配额 · SKU 定价"]
        B2["用户权益状态主表（agent_owner_entitlements）<br/>当前套餐 · 状态 · 有效期 · 来源 · 实时用量"]
    end

    subgraph OUT["统一权益输出（稳定契约 GET /api/v1/entitlements/me）"]
        C1["Web 个人设置页与业务入口<br/>订阅与用量呈现 · 新功能隐式解锁"]
        C2["Agent 平台鉴权与计量<br/>模型/Skill 授权 · Token/次数扣减"]
        C3["未来新业务模块<br/>知识图谱 · Auto Research · 库容量等"]
    end

    A1 -->|"EntitlementService 单写入口"| B2
    A2 -->|"EntitlementService 单写入口"| B2
    B1 -.->|"定义驱动与版本发布"| B2
    B2 -->|"只读消费（零打断）"| C1
    B2 -->|"只读消费（Grant 隔离）"| C2
    B2 -->|"只读消费"| C3
```

基于上述架构，确立 6 项核心设计取舍：

1. **严格守住「两类写入 + 一个中枢 + 统一输出」信任边界**
   - *原因*：系统只信任统一权益管理系统，管理系统只信任「管理员赠予（`admin`）」与「用户自主购买（`billing`）」两类业务写入（外加注册初始化 `registration`、到期回落 `expiry`、同档追平 `rollout` 等系统自动流转）。Web、Agent 与未来新业务模块全部只读消费统一输出，杜绝各端各自维护状态带来的“对齐问题”。
2. **保留固定三档（`basic` / `pro` / `research`），暂不做动态增删档位**
   - *原因*：现有注册初始化（`defaults.py`）、到期懒回落（`lifecycle.py`）和 Pro 升 Research 折价（`billing/service.py`）均围绕固定三档建立。保持三档结构能避免大范围重写核心边界，把精力集中到高频运营能力与平滑升级上。
3. **沿用不可变 Policy 版本底座，改为「在线拉取能力 + 表单编辑 + Diff 预览」**
   - *原因*：不破坏 Ed25519 Grant 签名、CallPermit 扣减与对账防线；通过在线同步 Agent 能力目录、自动继承模型预算并生成版本 Diff，把审批单号改为选填、变更原因必填，兼顾安全性与发布效率。
4. **权限矩阵采用「Models + Business Skills + 平台 Features」统一维护**
   - *原因*：贴合仓库现有的 Agent 能力分层——`platform` 底座工具与 `shared` 共享科研工具默认三档全开；管理员按档位勾选「可用模型」「Business Skill」（自动连带 `owned_tools` 与依赖校验）以及「平台 Feature 开关/数值上限」；能力目录漂移时后台高亮提示人工确认，**绝不静默将高价新模型放给低档位**。
5. **商品采用「套餐 Profile + 周期 SKU」两层配置，升级沿用「标准月付价差折算」**
   - *原因*：价格与文案配置和底层权限 Policy 解耦，改价仅对新订单生效，历史与已支付订单严格按 `order.snapshot` 结算履约；Pro 有效期内升级 Research 统一按「`(Research 标准月付价 - Pro 标准月付价) × 剩余自然月`」无状态折算，天然兼容多周期续费叠加与管理员赠予的 Pro 权益。
6. **配额聚焦「每日总 Token 可配 + Skill 日/月次数限额」，存量升级采用「惰性无感追平 + 零打断」**
   - *原因*：精准补齐高成本 Skill 的防刷护栏；存量用户仅在无活跃 Grant 时于 `reconcile_owner` 边界惰性追平，前端静默刷新且绝不中断正在执行的 Agent 思考任务。

---

## 三、具体改动项

### 3.1 统一数据模型（Backend 业务库单一事实源）

1. **套餐定义层**
   - **新增 `billing_plan_profiles`（套餐商品展示与平台功能权益表，固定 3 行：`basic` / `pro` / `research`）**
     - 字段：`plan_id` (PK)、`display_name_zh`、`display_name_en`、`description_zh`、`description_en`、`benefits_json`（中英文权益亮点列表、图标标识、排序）、`features_json`（平台级功能开关与数值上限，如 `knowledge_graph`、`auto_research`、`private_paper_limit`）、`updated_at`、`updated_by`。
   - **新增 `billing_plan_skus`（多周期售卖 SKU 表）**
     - 字段：`sku_id` (PK)、`plan_id` (`pro` | `research`)、`billing_cycle` (`monthly` | `quarterly` | `yearly` | `custom`)、`duration_months` (1–12)、`amount_fen`（现价，单位分）、`original_amount_fen`（划线原价，可空）、`currency` (`CNY`)、`badge_text`（角标文案，如 `推荐` / `省 20%`）、`enabled`（启停售）、`is_standard_monthly`（标识用于升级折价基准的标准月付 SKU）、`sort_order`、`updated_at`。
     - 约束：每个付费档位必须有且仅有 1 个启用的 `is_standard_monthly = true` SKU。
   - **扩展 `agent_plan_releases`**
     - 新增 `auto_rollout` (bool，默认 `true`，控制是否开启存量用户惰性自动追平)、`published_by`、`release_note`。
2. **用户权益状态层**
   - **唯一主表 `agent_owner_entitlements`**：继续作为用户当前套餐、状态、有效期与来源的唯一事实源，收口为仅通过 `EntitlementService` 写入（严格校验 `admin` / `billing` 业务来源及系统生命周期流转，共用 `admin_lock` 与行锁防止并发覆盖，全量写入 `agent_entitlement_audit`）。
   - **扩展 `billing_orders`**：新增 `sku_id`（可空，兼容历史订单），继续复用 `snapshot` 保存下单瞬间价格、周期与 `owner_snapshot`。
   - **向后兼容扩展 `EntitlementRule`（`apps/backend/app/services/agent_entitlements/policy.py`）**：
     - 新增可选字段 `natural_period: Literal['day', 'month'] = 'day'`（不填默认按天，完全兼容历史 Policy JSON）。
     - `EntitlementRule.window()` 在 `window_type == 'natural'` 且 `natural_period == 'month'` 时，按 `Asia/Shanghai` 当月 1 日 `00:00:00` 至下月 1 日 `00:00:00` 计算周期窗口。

---

### 3.2 核心链路改动

1. **后台可视化编辑与一键发布**
   - **在线能力导出**：Agent 侧新增内部只读接口导出完整能力清单（含 `ModelIdentity` / `ToolIdentity` / `SkillIdentity`、SHA256 版本摘要、`platform`/`shared`/`skill_local` 分层标记及 `owned_tools`/`dependencies`）。
   - **预算自动继承**：编辑器打开时自动沿用当前已发布版本的 `model_budget_profiles` 与 `model_risk_profile`；对于新发现的模型，提供默认推荐预算模板并支持表单微调。
   - **Diff 预览与发布**：点击「预览发布」后，后端 Dry-Run 生成三档 Policy 并返回与上一版的变更 Diff（模型增减、Skill 增减、配额变动）；填写**变更原因（必填）**与**审批记录（选填）**后原子发布，同时折叠保留原有 JSON 导入作为应急兜底。
2. **动态权限矩阵与未来新业务扩展**
   - Admin 统一维护三块矩阵：**Models × 三档**、**Business Skills × 三档**（勾选 Skill 自动连带 `owned_tools` 并校验 `dependencies` 完整性）、**平台 Features × 三档**（开关或数值上限，供未来 Web/Agent 新业务直接复用，无需前端发版）。
   - `platform` 与 `shared` 通用工具折叠展示为默认全开；Agent 在线目录与已发布套餐存在增删差异时，页面顶部高亮横幅提醒管理员确认。
   - 清理 `admin.py` 中 `deep_research = (plan_id == 'research')` 的硬编码，改为从 `permission_snapshot.capabilities` 动态读取已授权的 `skill:*` 列表。
3. **多周期 / 价格商品化管理与后台订单查询**
   - Admin 新增「商品与定价」配置页，维护三档中英文展示文案、权益亮点列表以及 `pro` / `research` 的月付/季付/年付 SKU（现价、划线价、角标、启停售）。
   - Admin 新增只读「订单查询」视图，支持按用户邮箱、订单号、支付/履约状态检索订单，便于排查支付到账与 Grant 阻塞问题。
   - Web 订阅接口 `/api/v1/billing/plans` 改为读取 DB 动态返回，下单兼容 `sku_id` 与旧版 `plan_id`。
4. **配额规则扩展（每日总 Token + Skill 次数限额）**
   - 三档 `daily-tokens` 限额数值支持在编辑器中直接修改（沿用 `quota_pool = 'formal-daily-tokens-v1'`）。
   - 对已授权的 Business Skill，支持设置限额方式：**不限次**（走免费规则）、**按上海自然日限 N 次**或**按上海自然月限 N 次**（生成独立 `attempted_units` 规则写入 `EntitlementPolicy.rules`）。
5. **统一权益输出契约（`GET /api/v1/entitlements/me`）**
   - 收口当前分散的订阅与用量查询接口，向 Web、Agent 及未来新业务模块提供结构稳定的唯一权益快照：

   ```json
   {
     "plan": {
       "id": "research",
       "name": "Research 研究版",
       "status": "active",
       "expires_at": "2027-02-27T00:00:00Z",
       "source": "billing"
     },
     "quotas": [
       { "key": "daily-tokens", "metric": "tokens", "limit": 3000000, "used": 120000, "held": 0, "remaining": 2880000, "period": "day", "reset_at": "2026-12-10T00:00:00+08:00" },
       { "key": "skill-limit:deep-research", "metric": "attempted_units", "limit": 10, "used": 3, "held": 0, "remaining": 7, "period": "month", "reset_at": "2027-01-01T00:00:00+08:00" }
     ],
     "capabilities": {
       "models": ["model:openlux/deepseek-v4.1-flash", "..."],
       "skills": ["skill:deep-research"]
     },
     "features": {
       "knowledge_graph": true,
       "auto_research": false,
       "private_paper_limit": 5000
     },
     "rollout_status": {
       "pending_upgrade": false,
       "reason": null
     }
   }
   ```

6. **存量用户惰性平滑升级与「运行中思考任务零打断」保障**
   - **后端快照隔离**：正在进行的 Agent 思考与工具调用持有已签发的 Ed25519 Grant，Admin 发版、调整配额、改价格或开关绝不中止或干扰在途任务。
   - **惰性追平边界**：扩展 `lifecycle.py` 的 `reconcile_owner`，当检测到未过期、已启用的用户在同档下存在 `auto_rollout = true` 的新 `policy_revision` 时，自动调用 `assign_policy` 切换，**完整保留原到期日、`source` 及共享配额池当日已用额度**；若遇未关闭 Grant（`ACTIVE_GRANTS_REQUIRE_DRAIN`），静默跳过不中断本次请求（并在 `rollout_status.pending_upgrade` 中标记），待当前任务结束后的下一次请求自然完成追平。
   - **前端静默刷新**：Web 全局 `useEntitlements()` Hook 仅在登录、切回标签页、支付完成或缓存过期时静默拉取 `/api/v1/entitlements/me`，**绝不整页重载、不打断正在生成的对话流、不清空输入框、不弹阻断弹窗**。
   - **Admin 看板**：套餐预览卡片展示各档位版本分布（当前最新版人数 / 待追平旧版人数 / 活跃 Grant 阻塞人数），支持一键跳转用户列表筛选阻塞名单，复用现有 Grant 对账关闭工具。
7. **用户侧呈现设计（落地在「设置 → 订阅」与「设置 → 用量统计」）**
   - **设置 → 订阅（`subscription-panel.tsx`）**：
     - **当前订阅卡片**：统一从 `/api/v1/entitlements/me` 渲染当前套餐名称、状态（生效中 / 已到期 / 已停用）、有效期至、每日额度及已解锁的核心能力/新功能标签；若存在在途思考任务导致新版本待生效，仅展示温和提示（如「新权益版本已就绪，将在当前任务完成后自动生效」）。
     - **三栏套餐卡片**：由 DB 动态驱动，新增周期切换器（月付 / 季付 / 年付）、动态现价/划线价/角标、中英文简介与权益亮点列表，以及对应的购买、续费与 Pro→Research 折价升级入口。
     - **用量概览与近期订单**：保持紧凑汇总卡片，并支持跳转至用量统计详情。
   - **设置 → 用量统计（`usage-panel.tsx`）**：
     - 统一遍历渲染 `/api/v1/entitlements/me` 返回的全部 `quotas`：除原有的「每日 Token 额度（已使用 + 任务预留 + 下次重置时间）」外，自动新增各限次 Skill 的用量进度卡（如「Deep Research 本月已用 3 / 10 次 · 下次重置：次月 1 日 00:00 Asia/Shanghai」）。
   - **其他业务入口隐式联动**：Agent 对话页的模型选择器、Skill 开关以及未来 Web 新功能入口均只读消费 `useEntitlements()`，Admin 后台调整权限后，用户在下次新建对话或进入个人设置页时自动解锁呈现，无需感知版本发布过程。

---

### 3.3 接口与模块改动清单

| 所属模块 | 改动位置 / 接口 | 改动说明 |
| --- | --- | --- |
| **Agent** | `GET /internal/v2/management/capability-export`（新增） | 实时导出带身份摘要与分层/依赖元数据的能力清单 |
| **Backend (Admin)** | `GET /api/v1/admin-console/plans/editor`（新增） | 返回三档当前配置、在线能力目录、目录漂移差异、模型预算与版本分布 |
| **Backend (Admin)** | `POST /api/v1/admin-console/plans/preview-publish`（新增） | 表单 Dry-Run 校验并生成三档 Policy 变更 Diff |
| **Backend (Admin)** | `POST /api/v1/admin-console/plans/publish-visual`（新增） | 原子发布新版本并支持设置 `auto_rollout` 开关 |
| **Backend (Admin)** | `GET/PUT /api/v1/admin-console/billing/catalog`（新增） | 读写 `billing_plan_profiles`（含 `features_json`）与 `billing_plan_skus` |
| **Backend (Admin)** | `GET /api/v1/admin-console/billing/orders`（新增） | 分页查询用户订阅订单与履约状态 |
| **Backend (Unified)** | `GET /api/v1/entitlements/me`（新增） & `EntitlementService` | 全平台统一权益只读输出契约 & 收口 `admin` / `billing` 单写入口 |
| **Backend (Core & Billing)** | `policy.py`、`plans.py`、`lifecycle.py`、`billing/service.py`、`api/billing.py` | 支持 `natural_period` 月度窗口、Skill 次数规则、惰性追平、DB 驱动商品目录与 `sku_id` 下单 |
| **Admin 前端** | `apps/admin/src/features/PlansPage.tsx` 及新增商品/订单子视图 | 可视化套餐与 Feature 编辑器、Diff 确认弹窗、版本分布看板、SKU 定价与订单查询 |
| **Web 前端** | `useEntitlements()` Hook、`subscription-panel.tsx`、`usage-panel.tsx`、`clients/backend/billing.ts` | 统一消费 `/api/v1/entitlements/me`，渲染动态文案、多周期 SKU、Skill 用量进度与静默刷新 |

---

## 四、改动后的预期效果（Before vs After）

| 维度 | 改造前（现状） | 改造后（预期效果） |
| --- | --- | --- |
| **套餐配置与发布** | 线下跑 Python 脚本导 JSON → 手动上传 → 填两份审批单号 | 后台实时拉取 Agent 能力目录，勾选修改后查看 Diff 一键发布 |
| **新模型 / 新 Skill / 新功能上线** | 三档默认共享全部模型，新 Skill 与业务功能开关耦合在代码里 | 新模型/Skill 出现时后台主动告警提示，Web/Agent 新功能通过 Admin 勾选即可分配到对应套餐 |
| **多端数据对齐** | Web 订阅、Agent 额度、前端文案分散在多个接口与硬编码中 | 全平台只认统一权益管理系统输出（`/api/v1/entitlements/me`），前后端与 Agent 永远保持一致 |
| **成本与风控能力** | 仅有每日总 Token 上限，高成本 Skill 无法单独限次 | 支持每日 Token 随时调整 + Deep Research 等高消耗 Skill 按日/月限次 |
| **商业化与定价运营** | 价格、单月周期、权益文案全部写死，改价需改代码发版 | 支持月/季/年多周期 SKU、划线价、角标与中英文文案热配置，改价不波及旧订单，后台可查单排障 |
| **用户侧体验与任务稳定性** | 发版后老用户长期滞留旧版，管理员强切易被运行中任务报错拦截 | 个人设置页清晰呈现套餐与多维度用量；用户无感自动追平新版，运行中思考任务零打断 |
