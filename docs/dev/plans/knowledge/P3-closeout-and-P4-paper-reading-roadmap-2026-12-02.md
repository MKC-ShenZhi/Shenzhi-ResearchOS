# 论文阅读模块 P3 收尾与 P4 开发规划

- 规划日期：2026-12-02
- 目标项目：ShenZhi ResearchOS（`shenzhi`）
- 目标分支：`feat/paper-reading-iteration`
- 状态：规划稿；不代表 P3 收尾或 P4 已开始/完成。
- 依据：用户提供的《深知论文阅读模块：P3 收尾与 P4 开发规划.pdf》及本地仓库代码、开发记录核对。

## 1. 分支基线与开发策略

截至本规划核对时，本地分支和 `origin/feat/paper-reading-iteration` 均指向 `a1df6bf`，工作区干净。分支包含 P1（`9061655`）、P2（`d485820`）和 P3 主体（`a1df6bf`）相关提交。P3 主体已有开发记录，但仍需收尾；P4 尚无实现。PDF 中的分支提交信息是 2026-12-02 分析快照，不应替代每次开工前的实时 Git 检查。

沿用“连续完成 P3 收尾和 P4 功能开发，开发期间只做必要的轻量检查，P4 后集中全局回归”的节奏。P3 收尾要处理影响后续交互的状态一致性和 P2 数据可靠性问题；不提前做大规模浏览器回归。每阶段按任务范围做轻量类型/定向检查，最终验收集中在 P4.5。

继续在现有 `feat/paper-reading-iteration` 分支开发，按 P3 收尾、P4 里程碑分别提交。此规划不授权推送或合并；最终通过 PR 合并到 `dev`，执行前遵从届时用户授权和仓库 Git 约定。

## 2. 当前实现核对

### 已具备

- P1 论文阅读工作台和 PDF 阅读基础。
- P2 标注/笔记 API、持久化、锚点、高亮与笔记 UI 主体。
- P3 引用导出、选段问答、流式选段翻译、译文展开、摘要三态双语阅读及翻译结果保存笔记。
- Agent `read_paper` 能力可供生成论文导读稿时复用。
- Assistant 收起状态和保留组件的右侧面板布局基础。

### 仍需收尾或最终验收

- PDF 选区“翻译”目前打开 Assistant 并设置待翻译选区；用户还需再点“开始翻译”，尚非一键启动，也没有 PDF 附近的独立浮动译文卡片。
- 自定义语言草稿与已提交目标语言偏好需要分离。
- Agent `done/stopped/failed/timeout/awaiting_input` 终态需明确映射；只有 `done` 且正文非空才算完成。
- 展开应接收当前选区匹配到的明确结果快照，不能读取最近一次全局结果。
- 展开前工具标签快照需独立保存；问答与翻译待处理选区需互斥；问答重试键需含完整锚点。
- P2 撤销恢复请求字段、自动保存串行化、创建入口一致性、锚点原文规范化恢复、定位等待 TextLayer 就绪及 Schema 对显式 `color: null` 的拒绝需核对和处理。
- P2 隔离迁移、真实 PDF/Agent、浏览器交互仍未验收。
- 仓库尚无论文音频导读/TTS API、Provider、音频客户端/播放器和专注阅读状态。

## 3. P3 收尾

### P3-C1：修复 P2 标注与笔记遗留

按以下顺序处理，避免翻译保存和笔记操作继续依赖不稳的一致性逻辑：

1. **R01 撤销恢复**：把完整 AnnotationItem 映射为创建 Schema 允许的字段（页码、类型、选中文字、笔记、颜色、文档指纹、锚点），不传 ID、论文 ID、版本和时间戳；恢复仍走统一 Provider 创建。
2. **R02 自动保存串行化**：采用单一保存执行器和 latest draft；存在 PATCH 时只更新最新草稿，PATCH 成功更新 version 后再串行提交下一草稿。编辑、改色、删除纳入同一协调机制；409 时保留草稿，禁止拿旧 version 自动盲重试。
3. **R03 创建入口统一**：所有创建（包括登录触发的特殊路径、撤销）统一调用 PaperAnnotationsProvider，统一撤销栈及查询缓存更新/失效。
4. **R04 锚点恢复**：规范化连续空白和 TextLayer 分段差异，同时保留规范化字符到原 TextNode 的位置映射；仅唯一匹配时恢复，不降低歧义保护。
5. **R05 定位时序**：先确保目标页进入渲染范围，等待目标 TextLayer 就绪，再用 requestAnimationFrame 测量并定位；完成后清理 pending 请求，不用固定延时冒充渲染就绪。
6. **R06 Schema**：缺省 color 可接受，显式 `null` 拒绝；`note_content: null` 仍允许清空批注。

完成标准：撤销可重新创建且恢复内容一致；连续快速编辑最终保存最新草稿且版本单调更新；创建入口共享状态；同页唯一规范化原文可恢复、重复匹配不恢复；未渲染页定位等待实际 TextLayer；Schema 的 null/缺省语义被定向用例覆盖。

### P3-C2：完成真正的一键选段翻译

选区工具条点击“翻译”后，立即以当前选区及当前有效目标语言启动/命中缓存翻译，并在 PDF 阅读区域附近显示独立浮动译文卡片。卡片绑定论文、页码、锚点、目标语言和请求代次，不能因右侧标签变化消失或串用其他选区结果。

卡片至少覆盖 idle/加载、流式、完成、失败/重试状态；复制、固定和展开只使用已完成译文。位置以 PDF 可视区域为参照，处理卡片尺寸、边界翻转/夹取、阅读区滚动及 resize；选择上下文失效或切换论文时取消/清理对应任务。固定/收回的语义要与展开区分：固定让卡片留在阅读区供持续查看，收回关闭卡片；展开进入现有 Assistant 阅读视图，关闭后返回卡片并保留结果和选区，不重跑 Agent。

### P3-C3：修复翻译与 Agent 状态

- 自定义语言使用独立草稿输入；仅提交合法非空语言后更新偏好并启动翻译。选择自定义项时不能用空串覆盖默认偏好。
- 只有 Agent `done` 且译文非空才进入 completed；stop、timeout、failed、awaiting_input 均按中断/失败处理，即使已有流式部分文本也不允许复制、固定、保存或展开为完成结果。
- 展开回调接收明确结果对象；结果必须匹配当前论文、选区（含锚点）和目标语言。
- 独立保存展开前右侧标签和移动端面板状态；收回恢复快照，不覆盖先前快照。
- 问 AI 清除待翻译选区，翻译清除待问答选区。
- `paperAgentRetryKey` 纳入 prefix、suffix、页面尺寸、rotation、rects 等锚点数据；同页相同文本不同位置不能共用重试任务。

### P3-C4：同步开发记录

更新 `docs/dev/records/knowledge/P2-paper-reading-development-2026-12-02.md` 与 `P3-paper-reading-development-2026-12-02.md`：记录当时实际 HEAD/提交状态、P2 遗留项逐条状态、P3 C1-C3 处理状态、真实运行过的轻量检查及仍未完成的外部/浏览器验收。不得把规划目标或未运行检查写作已通过。

### P3 完成验收

- 工具条一次点击启动翻译；PDF 附近卡片完成、失败可重试、复制/固定/收回/展开行为正确。
- 多选区、锚点、缓存、目标语言和终态隔离正确；展开不丢 Assistant 对话、工具标签、选区及结果。
- P2 的 R01-R06 处理完成，或逐项明确保留原因与风险。
- 问 AI、BibTeX、摘要三态、翻译存笔记链路仍可用。
- 仅做阶段必要的类型/定向检查；真实 PDF、在线 Agent 与完整浏览器验收留到 P4.5。

## 4. P4 开发

### P4.1：专注阅读模式

在 `PaperDetailPage` 引入独立 `focusReading` 状态，不复用 `assistantCollapsed`。布局根据实际 DOM 在专注状态隐藏 Assistant、分隔条、展开占位和移动端面板切换条；保留 PDF 顶栏、页码、缩放、滚动与阅读进度。通过按钮和 Escape 退出，协调 PDF 选区浮层对 Escape 的处理，避免一次按键触发多层关闭。

进入/退出不得卸载 PDF 阅读器或 Assistant，不得重置页码、滚动锚点、缩放、PDF 渲染、聊天、笔记编辑、翻译结果、工具标签或侧栏宽度；移动端进入前保存面板状态并在退出时恢复。顶部需有明确退出专注模式入口。

完成标准：桌面/移动端进入和退出正常；PDF 与 Assistant 持续挂载，阅读进度及其他工作状态不变；ESC 只执行当前最上层交互的一次关闭/退出。

### P4.2：AI 音频导读稿

复用现有 Agent Platform 和 `read_paper`，不新建 Agent Runtime 或第二套 PDF 读取能力。生成任务向 Agent 提供论文 ID、标题、摘要等元数据，要求实际调用/使用 `read_paper` 可读正文后再总结。默认普通话、3–5 分钟口播，约 800–1400 中文字符；术语保留、公式转为自然语言、不编造实验结果，并说明文本/图表提取能力边界，不能暗示已视觉理解 PDF 图表。

新增 Feature Prompt/格式规则和 Hook 管理生成、流式状态、取消、错误、重试及论文切换时取消旧任务。只将完整、成功稿件交给 TTS；TTS 失败保留稿件并允许只重试合成。

### P4.3：Backend TTS Provider 与 API

仓库目前没有已确认的 TTS Provider。供应商、API 协议、模型、声音和凭据是开工前置决策；不得编造服务地址/参数或提交密钥。通用 Provider 接口和配置字段可先规划，真实适配器必须按选定服务官方契约实现。

建议 Backend 分层：`integrations/audio/` Provider；`services/paper_audio_guide.py` 校验、调用和错误映射；`schemas/paper_audio_guide.py` 输入限制；`api/paper_audio_guide.py` 使用 `require_user` 的路由并在 `main.py` 注册。建议接口：`POST /api/v1/papers/{paper_id}/audio-guide/speech`，正文传导读文本及受限 voice/format，响应 `audio/mpeg` 二进制并设置 `Cache-Control: private, no-store`。

安全与资源约束：文本长度上限、Provider 超时、响应音频字节上限、请求取消/超时错误映射；API Key 只留 Backend；不收任意外部 URL；不持久化音频或新增数据库表。新增配置同步到 `apps/backend/.env.example` 与 `infra/docker/env/backend.env.example`。Web 仅调用 ShenZhi BFF，不直连 TTS 服务。

### P4.4：播放器与页面整合

保持右侧四个一级标签不变；在论文信息面板增加“阅读工具 / 音频导读”区域。新增 `paper-audio-guide-panel`、`paper-audio-player`、Feature Hook/Prompt、Backend 客户端。`apps/web/clients/backend/http.ts` 增加复用身份初始化、超时和错误处理的二进制响应能力（如 `apiBlob`），不复制一套认证逻辑。

首期用 Blob URL 下载完整音频后播放，不宣传实时流式播放；使用原生 Audio 能力提供播放/暂停/继续、进度、时长和倍速。切换论文、替换音频和卸载时 revoke 旧 URL 并取消旧请求；TTS 失败时保留稿件，重试不重复调用 Agent。导读稿和音频不进 localStorage、数据库。专注模式中允许隐藏的右侧面板继续播放，顶部提供回到音频入口的方式。

### P4.5：全局回归与验收

集中执行：

1. 在明确配置的本机 loopback 且名称以 `_migration_test` 结尾的空隔离 PostgreSQL 上验证 P2 031 迁移 upgrade、结构/约束/索引和 downgrade。禁止使用开发、共享或正式数据库。
2. Web 类型检查、单元测试、ESLint、生产构建；Backend TTS 定向/全局测试及论文标注相关测试。
3. 真实浏览器桌面与移动端：PDF 选区翻译卡片、展开/收回、问答/锚点、专注阅读、笔记自动保存/冲突与撤销、摘要双语、BibTeX。
4. 有授权凭据和可用服务时验证真实 Agent `read_paper`、真实 TTS、播放进度/倍速、切换论文释放资源；另覆盖网络失败、Agent 超时、停止和 TTS 失败。没有服务凭据时标为外部依赖未验收，不能以 Mock 结果替代真实服务验收。
5. 修复回归问题并复跑受影响检查，最终记录实际环境、命令、结果和未完成边界。

## 5. 建议文件范围

### P3 收尾

只修改实际承载上述职责的现有文件：

- Web Feature：`PaperDetailPage.tsx`、`paper-agent.ts`、`use-paper-translation.ts`、`paper-translation.ts`、`annotations/paper-annotations-context.tsx`、`annotations/paper-notes-panel.tsx`、`annotations/pdf-selection-toolbar.tsx`、`annotations/resolve-anchor.ts`、`components/pdf-document-view.tsx`、`components/paper-pdf-viewer.tsx`、`components/paper-assistant-panel.tsx`、`components/right-panel.tsx`。
- 视实现需要新增 `components/paper-translation-popover.tsx`。
- Backend 仅在核对确认有缺口时调整 annotation Schema/service 和对应测试。
- 扩展 `apps/web/tests/knowledge/` 对应定向用例；更新 P2/P3 开发记录。

### P4

- Backend：新增音频导读 API/Schema/Service、音频 Provider adapter；修改 config、`main.py`、两份 Backend 环境变量示例和 TTS 测试。
- Web：修改 Backend HTTP 客户端，新增音频 API 客户端；Feature 增加稿件规范、Hook、音频面板和播放器；修改 `PaperDetailPage.tsx`、`paper-topbar.tsx`、`paper-info-panel.tsx`、`right-panel.tsx`、`globals.css`；新增专注模式与音频定向用例。
- 新增 P4 开发记录和全局验收记录。P4 不新增数据库迁移。

以上是建议范围，若实现前检查发现职责已有迁移或命名不同，以当前代码为准；不要创建重复组件。不得顺带重构其他模块或扩大到 P1-P3 以外的论文阅读功能。

## 6. 依赖、风险和决策门

1. **TTS 供应商与凭据**：P4.3 前明确真实供应商、官方 API/模型/声音、开发环境凭据提供方式、限额/费用及可用性。未确定前可完成 P4.1 和 P4.2；P4.3 的真实适配、P4.4 真实播放与服务验收不得用假接口宣称完成。
2. **P3 浏览器浮层**：位置同时受滚动、缩放、选区锚点和响应式视口影响，开发期只做必要交互检查，列入最终真实浏览器回归。
3. **长 PDF 输入限制**：Agent 单次 `read_paper` 默认长度有限且无图像理解。稿件应显式依赖成功读取到的文本，标示覆盖边界；不宣称整篇所有页面或图表都已分析。
4. **P2 迁移隔离**：迁移验证必须显式隔离，不得从 `CHAT_DATABASE_URL` 猜测数据库目标。
5. **工作区与 Git**：开工前重新检查分支、HEAD、工作区、origin/dev 关系和运行服务；保留已有用户改动。按 P3、P4 阶段提交，不推送、不合并，除非用户另行明确要求。

## 7. 推荐实施顺序

```text
P3-C1  P2 数据可靠性遗留
   ↓
P3-C2 + P3-C3  PDF 一键翻译卡片与状态一致性
   ↓
P3-C4  同步真实开发记录并完成阶段提交
   ↓
P4.1  专注阅读
   ↓
P4.2  基于 read_paper 的导读稿
   ↓
[确认真实 TTS Provider 与凭据]
   ↓
P4.3  Backend TTS → P4.4 前端播放器与整合
   ↓
P4.5  集中全局回归、浏览器与隔离迁移验收
```

P3 的轻量检查保护新增状态逻辑；P4.5 再承担整套端到端验收。若 TTS 决策暂缺，先完成不依赖供应商的 P4.1/P4.2，并将 P4.3/P4.4 服务集成列为待决策事项，不制造虚假完成度。
