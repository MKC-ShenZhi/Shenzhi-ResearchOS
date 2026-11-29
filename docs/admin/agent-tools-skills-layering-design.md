# Admin & Agent：Tools 与 Skills 统一分层管理设计

> 本文沉淀深知 Agent 能力层（Tools / Skills）的统一分层架构与分阶段落地设计：以 **目录结构与 `SKILL.md` 为唯一真源（0 新建数据库表、0 新增后端代理路由、纯只读 `GET`）**，在第一阶段完成契约补齐、只读静态 AST 专属工具扫描、双向依赖聚合、防错卡口、执行内核加固（`latent` 拦截与 `runtime.py` 去业务化）及 Admin 合并分层折叠视图；第二阶段在第二个真实业务 Skill 立项时推进 Run 级严格隔离装配、`ToolRegistration` 唯一注册源、`SkillStore.tools_by_skill()`、强弱依赖与 v2 套餐联动。

---

## 一、背景与设计目标

### 1. 现状与痛点
- **历史 MVP 耦合**：当前 13 个内置 Tool 与唯一的 `deep-research` Skill 最初围绕深知 MVP 一起搭建，难以直观区分平台底层原语、跨业务复用工具与单 Skill 专属工具。
- **管理视图割裂**：Admin 原 `Tools` 和 `Skills` 是两个独立平铺表，无法直观看到“某 Skill 编排收纳了哪些 Tool”以及“某共享 Tool 被哪些 Skill 复用、改动影响面多大”。
- **只读管理安全边界**：只读管理接口（`GET /tools`、`GET /skills`）不应通过 `SkillStore.tools()` / `importlib.exec_module` 执行第一方 `tools.py` 模块代码。

### 2. 设计目标
1. **统一收纳 + 内部分层**：将 Tools 与 Skills 收拢在同一能力视图下，上层体现 Skill 对多 Tool 的编排与收纳，下层体现 Tool 的原子性与跨 Skill 复用。
2. **约定优于配置**：目录位置与 `SKILL.md` frontmatter 即声明来源，第一阶段零手工分类表与数据库迁移；第二阶段通过 `ToolRegistration` 彻底消除 `composition.py` 与 `management_catalog.py` 两处清单重复。
3. **渐进演进、严守边界**：第一阶段严守纯只读 `GET` 管理目录与既有 v2 授权语义；同时补齐执行内核两处底座加固（`ToolRegistry.prepare()` 拦截未启用 `latent`、`runtime.py` 剥离业务装配迁回 `composition.py`），为第二阶段铺路。

---

## 二、核心概念：三层分层 + 双向引用模型

```mermaid
flowchart TB
  subgraph L3["上层 · Skills（编排与方法论层）"]
    S1["skill:deep-research<br/>(SKILL.md 声明 dependencies)"]
    S2["未来 skill:xxx<br/>(SKILL.md 声明 dependencies)"]
  end

  subgraph L2["底层 · Skill 专属工具（skill_local）"]
    TL["skills/<name>/tools.py<br/>自动归属 owner_skill"]
  end

  subgraph L1B["底层 · 共享业务工具（shared）"]
    TS1["paper_search / paper_detail / citation_graph"]
    TS2["web_search / read_paper / fetch_url"]
    TS3["draw_chart / image_search"]
  end

  subgraph L1A["底层 · 平台底座原语（platform）"]
    TP1["read_skill / ask_user"]
    TP2["read_file / write_file / edit_file"]
  end

  S1 -. 声明依赖 .-> TS1
  S1 -. 声明依赖 .-> TS2
  S1 -. 声明依赖 .-> TS3
  S1 -. 声明依赖 .-> TP2
  S2 -. 复用 .-> TS1
  S2 -. 复用 .-> TS2
  S2 == 私有归属 ==> TL
```

### 层级定义与约定

| 层级 | `layer` 枚举值 | 定位与位置约定 | 当前成员 | 演进规则 |
| --- | --- | --- | --- | --- |
| **上层 · Skills** | — | `apps/agent/skills/<name>/SKILL.md`（及可选 `skills_vendor/`） | `deep-research`（1 个） | 新增 Skill 只需建目录写 `SKILL.md`，在 frontmatter 声明 `dependencies` |
| **底层 · Skill 专属工具** | `skill_local` | `apps/agent/skills/<name>/tools.py`（须使用静态可识别的 `@tool(...)` / `FunctionTool(...)` 声明） | 预留（当前 0 个） | 自动归属 `owner_skill=<name>`，**不在 `SKILL.md` 重复声明**；被第二个 Skill 复用时提升至 `capabilities/` 转为 `shared` |
| **底层 · 共享业务工具** | `shared` | `apps/agent/src/agent_app/capabilities/` | `paper_search`、`paper_detail`、`citation_graph`、`web_search`、`read_paper`、`fetch_url`、`draw_chart`、`image_search`（8 个） | 面向科研检索、阅读与可视化等业务域，可被日常对话与多个 Skill 复用 |
| **底层 · 平台底座原语** | `platform` | `apps/agent/src/agent_app/extensions/` 及框架交互原语 | `read_skill`、`ask_user`、`read_file`、`write_file`、`edit_file`（5 个） | 纯运行时 / 工作区 / 交互 / 技能装载原语，不绑定具体业务领域 |
| **历史观测兜底** | `unknown` | 仅历史调用出现、当前未注册的工具 | 动态观测 | 向后兼容，不中断列表展示 |

---

## 三、分阶段路线：第一阶段（已落地） vs 第二阶段（蓝图）

### 第一阶段（本期实施，已落地）
- **跨服务契约扩展**：在 `packages/agent-contracts/src/agent_contracts/management.py` 向后兼容新增 `Tool.{layer, owner_skill, used_by_skills}` 及 `Skill.{dependency_healthy, owned_tools, missing_dependencies, dependency_error, tool_inspection_status}`。
- **元数据与摘要同步**：为 `apps/agent/skills/deep-research/SKILL.md` 补齐 `dependencies` 列表，并同步刷新 `apps/backend/app/data/agent_default_plans.json` 对应摘要。
- **只读静态目录聚合与防错**：
  - `extensions/skills.py` 提供纯只读 AST 扫描 `inspect_skill_tool_specs(skill)`，绝不执行 `tools.py`；扫描失败或未识别到静态声明时返回 `status='failed'`，绝不静默伪装成“无专属工具”；
  - `management_catalog.py` 自动标注 `layer`、反算 `used_by_skills`，区分“未声明依赖（`not_applicable`）”与“格式错误（`dependency_healthy='no'` + `dependency_error`）”；
  - `apps/agent/tests/test_management_catalog_layering.py` 提供 CI 漂移卡口。
- **执行内核低风险加固**：
  - `ToolRegistry.prepare()` 强制拦截未启用的 `latent` 工具调用，`AgentRuntime` 的 `system(specs)` 同步排除 `latent` 工具；
  - 将 `runtime.py` 中残余的 `skills` / `ask_user` 装配迁回 `application/composition.py`（`assemble_capabilities` / `assemble_runtime`），由 AST 单测守护内核零能力层导入。
- **Admin 合并分层折叠 UI**：顶部导航收敛为「模型与供应商」与「Skills & Tools」，兼容 `#/agent/tools`、`#/agent/skills` 及详情路由；支持全层级向下折叠收纳、按 Skill 联动筛选、详情页通栏防留白展示，并将徽章语义收紧为**「声明完整」**（明确区分目录登记与运行态可用性）。

### 明确暂缓（留待第二阶段）
- **不改用户勾选 Skill 的运行期硬隔离链路**：`composition.py` 暂不按用户勾选裁剪 `SkillStore` 或按需激活 `skill_local`。
- **暂不抽取 `ToolRegistration` 统一注册中心**：当前仅 13 个内置工具，且 `management_catalog.py` 须无外部依赖构造 `ToolSpec`；待二期 Run 级装配时一次抽齐避免返工。
- **不改 v2 套餐/Permit 鉴权与数据库迁移**（0 新表、0 新迁移、纯只读 `GET`）。

---

## 四、第一阶段详细契约与规范

### 4.1 `packages/agent-contracts/src/agent_contracts/management.py`

#### `Tool` 新增字段
| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `layer` | `Literal['platform', 'shared', 'skill_local', 'unknown']` | `'unknown'` | 自动判定的工具所属层级 |
| `owner_skill` | `str \| None` | `None` | 仅当 `layer == 'skill_local'` 时为所属 Skill 名称 |
| `used_by_skills` | `list[str]` | `[]` | 所有在 `dependencies` 中声明引用了该 `tool_id` 的 Skill 名称（字典序） |

#### `Skill` 新增字段
| 字段 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `dependency_healthy` | `State` | `'unknown'` | **声明完整性**：无声明为 `not_applicable`；全部已登记为 `yes`；缺项或格式非法为 `no`；`integrity != 'yes'` 为 `unknown` |
| `owned_tools` | `list[str]` | `[]` | 经静态 AST 扫描发现的 `tools.py` 专属 `tool_id` 列表 |
| `missing_dependencies` | `list[str]` | `[]` | 声明在 `dependencies` 中但当前未登记的 `tool_id` |
| `dependency_error` | `str \| None` | `None` | 当 `dependencies` 格式非法（非字符串列表等）时的明确错误说明 |
| `tool_inspection_status` | `Literal['ok', 'failed', 'not_applicable']` | `'not_applicable'` | 专属 `tools.py` 静态 AST 扫描状态；存在 `tools.py` 但语法错或无静态声明时标为 `failed` |

### 4.2 第一方 `tools.py` 静态声明规范
- 第一方 Skill 若携带专属 `skills/<name>/tools.py`，**必须**使用顶层或函数内静态可识别的 `@tool(name="...", description="...")` 或 `FunctionTool(name="...", description="...")` 字面量声明，且由 `build_tools()` 实际返回。
- 只读管理目录永远通过 AST 静态解析发现它们，**禁止**在只读管理请求中 `importlib.exec_module`；若静态解析失败或识别为 0 项，`tool_inspection_status` 标为 `failed` 并在 Admin 显眼告警。

---

## 五、第二阶段演进设计（参照蓝图，本期不实施）

> 本节为后续引入第二个真实业务 Skill、推进多 Skill 并行开发时的明确实施蓝图，确保二期与一期建立的目录约定、契约和命名体系无缝衔接。

### 5.1 触发时机
满足以下任一条件时启动第二阶段：
1. 立项开发**第二个真实业务 Skill**（验证多 Skill 并行研发与隔离）；
2. 出现首个携带 `skills/<name>/tools.py` 的 **Skill 专属工具（`skill_local`）**，需要严格隔离可见性与执行权；
3. 套餐需要按角色/等级差异化组合开放不同的 Skill 与 Tool 集合。

### 5.2 统一工具注册真源（`ToolRegistration`）
- **解决痛点**：一期中 `management_catalog.py` 仍以 `groups = [...]` 手工列出内置工具分组，与 `composition.py` 存在两处维护。
- **二期方案**：在应用/能力注册边界抽象统一的 `ToolRegistration` 描述对象（携带 `factory`、`spec_factory`、`source`、`layer`、`owner_skill`、`conditions`、`delivery` 等元数据），由 `composition.py`（Run 级装配）与 `management_catalog.py`（无副作用只读目录投影）共享同一份注册表，彻底实现单点真源。

### 5.3 新增 `SkillStore.tools_by_skill()` 与 Run 级严格隔离装配
- **补齐接口**：在 `extensions/skills.py` 新增运行时方法 `SkillStore.tools_by_skill() -> dict[str, list[Tool]]`（仅用于运行期 Worker 装配，只读管理目录仍坚持 AST 静态扫描）。
- **双层强隔离原则**：
  1. **未勾选 / 未授权的 Business Skill 及其 `skill_local` 工具物理不入表**：`composition.py` 按本次 Run 用户显式勾选与授权集合过滤 `SkillStore`，未选中的 Skill 既不注入 `available_skills`，其专属工具也**压根不装进本次 Run 的 `ToolRegistry`**；
  2. **已授权但待按需激活的专属工具走 `latent` 懒加载**：已授权未强选的 Skill 专属工具以 `ToolRegistry(..., latent=skill_local_names)` 注册（默认不进 `wire`、不进 `system(specs)`，且一期已在 `ToolRegistry.prepare()` 补齐拦截兜底）；
  3. **双路径激活**：
     - 显式选择（`forced_skills`）：`build_runtime()` 装配期直接将其 `owned_tools` 从 `latent` 移出；
     - 模型自主装载（`read_skill(name=...)`）：改造 `read_skill_tool()` 返回 `ToolOutput(content=..., added_tool_names=tuple(owned_tool_names))`，由 `AgentRuntime` 既有钩子调用 `registry.enable(...)` 从下一轮生效。
- **专属 → 共享平滑升级**：当第二个 Skill 也需要某 `skill_local` 工具时，将其实现从 `skills/<origin>/tools.py` 迁入 `capabilities/` 注册为 `shared`，并在两个 Skill 的 `SKILL.md` `dependencies` 中引用同一 `tool:<name>`（保持 `capability_id` 稳定）。

### 5.4 健康状态三层拆分与强弱依赖校验
- **明确拆分三类状态**（不再混用一个健康徽章）：
  1. **声明完整性（一期已有）**：`SKILL.md` 声明的依赖格式是否合法、目标 `tool_id` 是否已在目录登记；
  2. **运行可用性（二期新增）**：当前运行模式、工作区挂载、用户权益与上游外部凭据是否满足；
  3. **Worker 部署态（二期按需接入）**：目标 Worker 实际加载的 capability digest 是否与 API 目录一致。
- **强弱依赖分层**：既有 `dependencies` 收紧为**必需依赖**，向后兼容新增 `optional_dependencies: [tool:xxx, ...]`（如 `draw_chart` / 工作区工具在无工作区场景下允许降级）；必需依赖缺失时，自主发现路径过滤隐藏、显式 `forced_skills` 路径在进入 LLM 循环前快速返回结构化错误。

### 5.5 v2 套餐依赖发布卡口与并行交付 SOP
- **套餐发布校验**：在 `apps/backend/app/services/agent_entitlements/plans.py` 校验 `permission_snapshot` 时，若包含 `skill:<name>`，自动核对其 `owned_tools` 与必需 `dependencies` 均在同一授权集中，避免运行到 `CallPermit` 阶段才因缺底层 Tool 权限被拒。
- **计量边界不变**：Skill 激活仍按 `skill_activation` 独立记录，Tool 调用仍按各自 `tool:<name>` 独立申请 `CallPermit` 与落账，保证审计可追溯。
- **并行交付 SOP**：打通「独立 Skill 包开发 → CI 校验 `dependencies` 与静态 `tools.py` → 导出 v2 能力摘要 → 套餐授权同步」标准流程，支持 1–2 人并行交付新 Skill。

---

## 六、第一阶段最小改动清单与验收标准

| 范围 | 文件 | 改动内容 |
| --- | --- | --- |
| Contracts | `packages/agent-contracts/src/agent_contracts/management.py` | 扩展 `Tool` 与 `Skill` 只读分层、双向索引、声明校验与扫描状态字段 |
| Agent | `apps/agent/skills/deep-research/SKILL.md` | 补齐 frontmatter `dependencies` 清单 |
| Agent | `apps/agent/src/agent_app/extensions/skills.py` | 新增纯只读静态 AST 扫描 `inspect_skill_tool_specs()`（区分 `ok / failed / not_applicable`） |
| Agent | `apps/agent/src/agent_app/management_catalog.py` | 移除读目录时的 `store.tools()` 执行，实现三层归属、双向索引与非法声明校验 |
| Agent | `apps/agent/src/agent_app/execution/tools.py` | `ToolRegistry.prepare()` 拦截未启用的 `latent` 工具调用 |
| Agent | `apps/agent/src/agent_app/execution/runtime.py` | 移除业务 `skills`/`ask_user` 装配，`system(specs)` 仅暴露已启用工具 |
| Agent | `apps/agent/src/agent_app/application/composition.py`、`facade.py` | 承接 `assemble_capabilities` / `assemble_runtime` 能力装配 |
| Agent Tests | `apps/agent/tests/test_management_catalog_layering.py`、`tests/unit/test_agent*.py` | 分层与 CI 漂移卡口、非法格式/扫描失败告警、`latent` 拦截与内核零能力导入 AST 守护 |
| Backend | `apps/backend/app/data/agent_default_plans.json` | 同步 `skill:deep-research` 版本摘要与 `catalog_revision` |
| Admin | `apps/admin/src/features/agent/AgentCapabilitiesPanel.tsx`、`AgentManagement.tsx`、`agent.css` | 收敛为「模型与供应商 / Skills & Tools」双 Tab、全层级向下折叠收纳、通栏详情页、兼容旧路由 |
| Admin Tests | `apps/admin/tests/agent-management-smoke.mjs` | 更新导航与 `#/agent/capabilities`、`#/agent/tools`、`#/agent/skills` 冒烟断言 |
| Docs | `docs/admin/agent-management-console.md`、`docs/admin/agent-tools-skills-layering-design.md` | 统一控制台导航口径与一/二期架构蓝图 |
