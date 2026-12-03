# Agent 业务能力规范接入与 Tools / Skills 统一分层设计

> 本文沉淀深知 Agent 能力层（Tools / Skills）的统一分层架构、Run 级隔离装配机制与新业务能力标准接入规范（SOP）。一、二阶段已全部落地：以 **目录结构与 `SKILL.md` 为唯一真源（0 新建数据库表、纯只读管理目录）**，实现“稳定执行内核 + 模块化能力层 + 面向业务的 Skill 扩展机制”。

---

## 一、总体架构：四层分工

```mermaid
flowchart TB
  subgraph L4["产品交互层 · Frontend (apps/web)"]
    F1["GET /api/v2/agent/config 数据驱动呈现"]
    F2["显示 SKILL.md label + 未授权套餐置灰禁用"]
  end

  subgraph L3["能力装配层 · Composition (apps/agent/application)"]
    C1["tool_registry.py (ToolRegistration 唯一真源)"]
    C2["composition.py (Run 级按勾选严格物理隔离 + 必需依赖校验)"]
    C3["export_capabilities.py (导出内置工具 + 专属工具 + skill_metadata)"]
  end

  subgraph L2["能力层 · Capabilities (主要业务迭代区域)"]
    direction LR
    SYS["System 默认能力（platform + shared）<br/>默认启用：检索 / 论文精读 / 网页抓取 / 工作区读写"]
    SK1["deep-research<br/>SKILL.md / references/"]
    SK2["新业务 Skill (如 drawing)<br/>SKILL.md + tools.py (SkillToolContext) + references/"]
  end

  subgraph L1["执行内核 · Execution (相对稳定)"]
    E1["AgentRuntime / ToolRegistry (latent 拦截)"]
    E2["Context & Memory / Model Provider / Worker / Task & State"]
  end

  L4 --> L3 --> L2 --> L1
```

---

## 二、核心概念：三层工具分层 + 双向引用模型

```mermaid
flowchart TB
  subgraph S["上层 · Skills（编排与方法论层）"]
    S1["skill:deep-research<br/>(dependencies + optional_dependencies)"]
    S2["新业务 skill:&lt;name&gt;<br/>(SKILL.md 声明 label 与 dependencies)"]
  end

  subgraph L2["底层 · Skill 专属工具（skill_local）"]
    TL["skills/&lt;name&gt;/tools.py<br/>自动归属 owner_skill"]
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

  S1 -. 必需依赖 .-> TS1
  S1 -. 必需依赖 .-> TS2
  S1 -. 可选依赖 .-> TS3
  S1 -. 可选依赖 .-> TP2
  S2 -. 复用 .-> TS1
  S2 == 私有归属 ==> TL
```

### 层级定义与约定

| 层级 | `layer` 枚举值 | 定位与位置约定 | 当前成员 | 演进规则 |
| --- | --- | --- | --- | --- |
| **上层 · Skills** | — | `apps/agent/skills/<name>/SKILL.md`（及可选 `skills_vendor/`） | `deep-research`（1 个） | 新增 Skill 只需建目录写 `SKILL.md`，在 frontmatter 声明 `label`、`dependencies` 与可选 `optional_dependencies` |
| **底层 · Skill 专属工具** | `skill_local` | `apps/agent/skills/<name>/tools.py`（须使用静态可识别的 `@tool(...)` / `FunctionTool(...)` 声明） | 按 Skill 按需扩展（已通过 `drawing` 样例端到端验证） | 自动归属 `owner_skill=<name>`，**不在 `SKILL.md` 重复声明**；被第二个 Skill 复用时迁至 `capabilities/` 转为 `shared` |
| **底层 · 共享业务工具** | `shared` | `apps/agent/src/agent_app/capabilities/` + `tool_registry.py` | `paper_search`、`paper_detail`、`citation_graph`、`web_search`、`read_paper`、`fetch_url`、`draw_chart`、`image_search`（8 个） | 面向科研检索、阅读与可视化等业务域，可被日常对话与多个 Skill 复用 |
| **底层 · 平台底座原语** | `platform` | `apps/agent/src/agent_app/extensions/` + `tool_registry.py` | `read_skill`、`ask_user`、`read_file`、`write_file`、`edit_file`（5 个） | 纯运行时 / 工作区 / 交互 / 技能装载原语，不绑定具体业务领域 |
| **历史观测兜底** | `unknown` | 仅历史调用出现、当前未注册的工具 | 动态观测 | 向后兼容，不中断管理目录展示 |

---

## 三、核心契约与运行机制

### 3.1 跨服务契约（`packages/agent-contracts`）
- `packages/agent-contracts/src/agent_contracts/management.py`：
  - `Tool`：`layer`（`platform` / `shared` / `skill_local` / `unknown`）、`owner_skill`、`used_by_skills`。
  - `Skill`：`dependency_healthy`（`yes` / `no` / `not_applicable` / `unknown`）、`dependencies`、`optional_dependencies`、`owned_tools`、`missing_dependencies`、`dependency_error`、`tool_inspection_status`（`ok` / `failed` / `not_applicable`）。
- `packages/agent-contracts/src/agent_contracts/wire.py`：
  - `AgentConfigWire.skills` 支持透传 `name`、`label`、`description`、`available`、`unavailable_reason`。

### 3.2 统一工具注册真源（`ToolRegistration`）
- `apps/agent/src/agent_app/application/tool_registry.py` 定义 `ToolRegistration` 与 `RuntimeToolContext(fast, knowledge, workspace_root, session_id, allow_shell)`，集中维护所有内置 `platform` 与 `shared` 工具。
- `composition.py`（Run 级装配）、`management_catalog.py`（无副作用只读目录投影）与 `export_capabilities.py`（v2 能力摘要导出）三处共同消费同一份注册表，彻底消除重复清单。

### 3.3 `SkillToolContext` 与纯只读静态扫描（`extensions/skills.py`）
- **轻量上下文契约**：`SkillToolContext(workspace_root, session_id, owner, mode, skill_root)`。第一方 `skills/<name>/tools.py` 的 `build_tools(ctx: SkillToolContext)` 可直接接收工作区与技能目录路径（同时向后兼容无参 `build_tools()`）；**不直接注入内部业务客户端**，跨领域能力通过 `SKILL.md` 声明共享工具复用。
- **只读静态 AST 扫描**：`inspect_skill_tool_specs(skill)` 静态解析第一方 `tools.py` 中的 `@tool(name="...", description="...")` / `FunctionTool(...)` 字面量与 `build_tools` 工厂，**禁止**在只读管理目录请求中 `importlib.exec_module`；扫描失败或未识别到声明时显式标为 `tool_inspection_status='failed'`。
- **运行期局部加载**：新增 `SkillStore.subset(names)`、`SkillStore.tools_for(name, ctx)` 与 `SkillStore.tools_by_skill(ctx)`，仅在运行期装配与离线能力导出时按需加载第一方 `tools.py`。

### 3.4 Run 级严格按用户勾选物理隔离（`composition.py`）
- `build_runtime()` 严格按本次 Run 用户显式勾选的 `forced_skills` 装配技能与专属工具：
  - **未勾选**：`active_store = SkillStore({})`，未选中的业务 Skill 不进 `available_skills`、不注入 `read_skill`、其 `skill_local` 工具**物理不装入 `ToolRegistry`**。
  - **已勾选**：使用 `source_store.subset(forced_skills)`，将选中 Skill 的 `skill_local` 工具通过 `SkillToolContext` 装配并直接激活，并将 `skill.body` 注入运行上下文。
  - **强弱依赖与启动前校验**：`dependencies` 为必需依赖，进入 LLM 循环前校验全部必需 `tool:*` 已在本次 Run 的工具集中，缺项立即抛出结构化 `BusinessError(20001, ...)`；`optional_dependencies` 为可选降级依赖（如无工作区时的绘图与文件工具），不阻断运行。
- `ToolRegistry.prepare()` 拦截未启用 `latent` 工具调用，`AgentRuntime`（`execution/runtime.py`）与能力层保持零导入隔离。

### 3.5 `/config` 数据驱动展示与权限透传
1. **Agent**：`apps/agent/src/agent_app/api/shared.py` 的 `agent_config()` 返回 `label: skill.label or skill.name`。
2. **Backend**：`apps/backend/app/api/agent.py` 的 `GET /api/v2/agent/config` 在 `AGENT_V2_ADMISSION=authorized` 时只读查询用户生效的 `EntitlementPolicy.permission_snapshot`，为每个 Skill 标注 `available` 与 `unavailable_reason`。
3. **Web**：`apps/web/clients/backend/agent.ts`、`apps/web/components/common/composer/composer.tsx`、`apps/web/features/agent-chat/shenzhi-ai-page.tsx` 与 `use-agent-launcher.ts` 优先展示 `skill.label ?? skill.name`，并将 `available === false` 的 Skill 置灰禁用，无需为新 Skill 修改前端代码。

### 3.6 v2 套餐去硬编码与依赖卡口（`plans.py`）
- `apps/backend/app/services/agent_entitlements/plans.py` 已移除对 `skill:deep-research` 的硬编码限制：
  - **默认保守开放**：未显式指定套餐归属的新业务 Skill 默认仅对 `research` 套餐开放；可通过 `skill_plans={'drawing': ['pro', 'research']}` 或 CLI 参数 `--skill-plans drawing=pro,research` 覆盖。
  - **专属工具随 Skill 裁剪**：某套餐未包含 `skill:<name>` 时，自动排除其 `owned_tools`。
  - **发布依赖校验卡口**：某套餐包含 `skill:<name>` 时，校验其全部 `owned_tools` 与必需 `dependencies` 均在同一套餐的 `permission_snapshot` 中，缺项直接抛出 `ValueError`。

---

## 四、新业务 Skill 标准接入指南（SOP）

以新增一个「科研绘图（`drawing`）」业务能力为例，开发团队只需聚焦业务本身，**无需修改** Agent 内核、装配层、管理目录、导出器、Web 前端或套餐构造器。

### 第一步：创建 Skill 目录与声明
在 `apps/agent/skills/<name>/` 下新建：
1. **`SKILL.md`**（必需）：
   ```markdown
   ---
   name: drawing
   label: 科研绘图
   description: 根据实验数据与论文结构生成科研级矢量图表。
   dependencies:
     - tool:paper_search
   optional_dependencies:
     - tool:write_file
   ---

   # 科研绘图
   ...
   ```
2. **`tools.py`**（可选，仅当需要该 Skill 专属工具时提供）：
   ```python
   from pydantic import BaseModel
   from agent_app.execution.tools import tool
   from agent_app.extensions.skills import SkillToolContext

   class FigureArgs(BaseModel):
       filename: str = "figure.svg"

   def build_tools(ctx: SkillToolContext):
       @tool(
           name="render_scientific_figure",
           description="生成科研图表并保存至会话工作区",
           params=FigureArgs,
       )
       async def render_scientific_figure(args: FigureArgs) -> str:
           target = ctx.resolve_workspace_path(args.filename)
           ...
           return target.name

       return [render_scientific_figure]
   ```
   > 安全与规范要求：
   > - 访问工作区或技能目录文件**必须**使用 `ctx.resolve_workspace_path(...)` / `ctx.resolve_skill_path(...)`。这两个方法要求对应根目录已设置，并拒绝解析后落在根目录外的路径，包括路径穿越、符号链接逃逸和根目录外的绝对路径。根目录内的相对回退合法。
   > - 专属工具必须使用静态可识别的 `@tool(name=..., description=...)` 或 `FunctionTool(...)` 字面量声明。`build_tools` 的每条可达路径都须返回可静态识别的非空工具集合。管理目录将无法确认的工厂标为 `failed`。系统自动归属 `owned_tools`，因此 `SKILL.md` 的 `dependencies` 只声明所依赖的底座和共享工具。
3. **`references/` 与 `scripts/`**（可选）：存放领域规范、配色模板或脚本，运行期按需通过 `read_skill(name, file="references/...")` 读取。

### 第二步：本地校验与测试
在提交前运行分层与端到端校验：
- `cd apps/agent && uv run --no-sync python -m pytest tests/test_management_catalog_layering.py tests/test_skill_onboarding_e2e.py -q`
- 验证静态 AST 扫描 `tool_inspection_status='ok'`、`dependency_healthy='yes'`、未勾选物理隔离与勾选后 `SkillToolContext` 注入均正常。

### 第三步：导出能力摘要并生成/发布套餐包
1. 导出当前 Agent 能力清单（含新增 Skill、`owned_tools` 与 `skill_metadata`）：
   ```bash
   cd apps/agent && uv run --no-sync python -m agent_app.export_capabilities --output capabilities.json
   ```
2. 生成三档套餐发布包（默认仅 `research` 可用，如需开放给 `pro` 加 `--skill-plans drawing=pro,research`）：
   ```bash
   cd apps/backend && uv run --no-sync python -m app.services.agent_entitlements.plans \
     --capabilities ../agent/capabilities.json \
     --release 20261202 \
     --model-budgets ... --risk-profile ... \
     --skill-plans drawing=pro,research \
     --output plans-bundle.json
   ```
3. 通过 Admin 控制台「套餐管理 → 发布与迁移」上传 `plans-bundle.json` 发布后，Web 前端 `/agents` 即可自动展示新 Skill。正式套餐仅启用已授权且 Agent 当前能力版本与已发布版本一致的 Skill。版本缺失或不匹配时，该项置灰。

### 演进规则：专属工具升级为共享工具
当第二个 Skill 也需要复用某个 `skill_local` 工具时：
1. 将其实现从 `apps/agent/skills/<origin>/tools.py` 迁入 `apps/agent/src/agent_app/capabilities/`；
2. 注册进 `apps/agent/src/agent_app/application/tool_registry.py`（自动转为 `layer='shared'`）；
3. 在两个 Skill 的 `SKILL.md` `dependencies` 中引用同一 `tool:<name>`（保持 `capability_id` 不变）。

---

## 五、核心落地文件与验证清单

| 范围 | 文件 | 职责说明 |
| --- | --- | --- |
| Contracts | `packages/agent-contracts/src/agent_contracts/management.py`、`wire.py` | `Tool`/`Skill` 分层与依赖字段、`AgentConfigWire.skills` 扩展 |
| Agent 注册与装配 | `apps/agent/src/agent_app/application/tool_registry.py`、`composition.py` | `ToolRegistration` 唯一真源、Run 级严格勾选物理隔离与依赖校验 |
| Agent 技能与目录 | `apps/agent/src/agent_app/extensions/skills.py`、`management_catalog.py`、`export_capabilities.py` | `SkillToolContext`、`subset()`/`tools_by_skill()`、纯只读 AST 扫描、能力导出 |
| Agent 内核与配置 | `apps/agent/src/agent_app/execution/tools.py`、`runtime.py`、`api/shared.py` | `latent` 拦截、内核去业务化、`/internal/v2/config` 透传 `label` |
| Backend 权限与套餐 | `apps/backend/app/api/agent.py`、`services/agent_entitlements/plans.py`、`data/agent_default_plans.json` | `/config` 按用户套餐标注可用态、去硬编码、依赖校验卡口与默认快照 |
| Web 前端 | `apps/web/clients/backend/agent.ts`、`components/common/composer/composer.tsx`、`features/agent-chat/*` | 数据驱动展示 `label`、未授权 Skill 置灰禁用 |
| Admin 控制台 | `apps/admin/src/features/agent/AgentCapabilitiesPanel.tsx`、`AgentManagement.tsx` | 「模型与供应商 / Token 用量 / Skills & Tools」三 Tab 视图 |
| 自动化测试 | `apps/agent/tests/test_management_catalog_layering.py`、`test_skill_onboarding_e2e.py`、`apps/backend/tests/test_agent_skill_onboarding.py` | 分层漂移卡口、最小 `drawing` Skill 全链路接入与套餐校验 |
