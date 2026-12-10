# 多 feat 集成 PR 就绪检查

检查基线：本地 `feat/integration-acceptance`，HEAD `d00f6e38`。初检结论：不建议合入 dev；修复后的当前状态见文末。本次仅检查，未修改业务代码、测试或运行配置，未推送或创建 PR。

## 范围与完整性

重新 fetch 后确认最新 origin/dev 与以下六个分支均为 HEAD 的祖先，无远程新增提交遗漏：payment-java-migration、my-paper-library-iteration、feature/paper-library、plan-management-redesign、scholar-showcase、funding-index-review。计划管理已包含于支付迁移，无须重复合并。工作区检查前干净。

## 必须处理的发现

### P1：学者机构图片字段破坏 Backend 到 Agent 契约

- 新增 `apps/backend/app/schemas/knowledge.py:665` 的 affiliation.path 字段。
- `apps/backend/app/api/agent.py:213` 将 affiliations 原样 model_dump 后传给 KnowledgeScholarProfileWire。
- packages/agent-contracts/src/agent_contracts/knowledge.py 的 KnowledgeScholarAffiliationWire 仅允许 institution、position，并禁止额外字段。
- 有机构数据的学者即使 path=None 也会产生 affiliations.0.path / Extra inputs are not permitted。完整后端测试中的 test_scholar_search_and_detail_project_only_author_data_fields 稳定复现。学者 Agent 搜索与详情共用投影函数，影响 Agent 科研工具，Web 学者页正常不代表此链路正常。
- 建议：Backend 在 Agent 边界显式投影机构的 institution、position，避免将 Web 展示专属字段传给严格 wire；保留新增 Web 图片字段，并补有图片、无图片、空机构测试。

### P2：分类页会议筛选在详情返回、刷新后丢失

- apps/web/features/knowledge/search/PaperClassificationBrowser.tsx:59、113、117。
- 会议选择仅更新组件 state，不写 URL；所有卡片 returnTo 又固定为 /knowledge/search?mode=classification。
- 实际浏览器复现：打开 /knowledge/search?mode=conference&conference=AAAI&year=2026，列表正确显示 AAAI 2026；点击论文详情，其 returnTo 已不含会议与年份；点击页面返回后 URL 变为 /knowledge/search?mode=classification，结果切回默认发现列表。
- 建议：会议/年份写入当前 URL，清除时同步清除；详情、图谱入口传入实际筛选地址，覆盖刷新和前进后退。

### P2：会议列表请求的加载、失败和空结果状态未接入界面

- apps/web/features/knowledge/search/PaperClassificationBrowser.tsx:110-112。
- 列表数据在会议模式使用 meetingPapers，但加载/失败/空结果分支始终读取 discovery；若首页发现已有数据而会议请求超时、报错或返回空列表，页面没有对应的错误、重试或空结果提示；发现请求失败还会给正常会议列表展示错误。
- 建议：按当前数据源统一选择列表状态及重试动作，并覆盖会议失败、空列表、首次加载及加载更多失败。
- 本项依据数据流与渲染分支检查，未对真实上游注入故障。

### P2：论文库迁移往返测试仍写死旧迁移终点

- apps/backend/tests/test_unified_library_migration.py:131。
- 在独立空库完整执行旧数据升级、约束、受保护降级和再次 upgrade head 后，current 正确为 040_merge_acceptance，断言仍要求 038_unified_library，导致检查失败。
- 本项属于测试与集成迁移图不兼容，不是本次发现的数据迁移失败。建议以 ScriptDirectory 获取当前 head，并检查实际 schema/数据状态，避免下次迁移新增后再次误报。

## 检查结果

| 检查 | 结果 |
|---|---|
| 前端完整测试（当前提交已有复验证据） | 607 通过、0 失败 |
| 前端 typecheck / lint（当前提交已有复验证据） | 通过；lint 3 条既有警告 |
| Next.js 正式构建 | 通过，包含新路由 |
| Admin 正式构建及类型检查 | 通过 |
| Backend 完整测试 | 764 项，594 通过、169 跳过、1 错误（上述学者契约） |
| Backend 资源校验 | 补挂 Web public 后 293 个主题图片断言通过；最初容器缺 Web 目录产生的失败已排除 |
| 独立数据库关键回归 | 70 项，66 通过、3 跳过、1 失败（上述迁移测试旧终点） |
| 干净数据库迁移 | auth SQL 与 Alembic upgrade head 均通过，单终点 040_merge_acceptance |
| Agent 目录与知识工具测试 | 16 通过 |
| Java 支付 SDK 网关测试 | 10 通过，无真实渠道调用 |
| Docker Full smoke | Web/BFF/Backend/Agent、业务 schema 与角色隔离检查通过 |
| 运行环境 | 原本地集成服务保持运行，未改业务数据库 |

数据库回归使用独立本机库 acceptance_e7a4c4d7_test、library_e7a4c4d7_migration_test、appearance_e7a4c4d7_migration_test；临时凭据文件已移除，库保留用于复查，不包含业务库复制数据。测试数据库由当前本机 PostgreSQL 实例承载，仅容器内部 loopback 连接。

详细日志位于本机 D:/Projects/worktrees/integration-acceptance/：backend-full-review-mounted.log、database-review.log、web-production-review.log、admin-build-review.log、agent-targeted-review.log、payment-review.log。

## 未验证范围

- 未执行真实支付宝/微信商户下单、扣款、线上回调和退款；部分支付联调测试因专用 PAYMENT_TEST_URL 未配置而跳过。
- 完整 Backend 中仍有 169 项 opt-in 测试未在本轮全部启用；本轮另以独立数据库覆盖主要新论文库与支付数据库路径。
- 未执行真实模型任务、邮件或全部外部科研服务故障演练；未把当前服务健康等同于这些能力已验收。
- 本次为静态代码检查、自动化回归与重点浏览器路径验证，不承诺穷尽所有界面组合。

以上四项修复并复验后，再判断集成 PR 是否达到合入 dev 的条件；真实支付上线验收与合入开发分支分别管理。


## 用户确认后的修复与当前结论

用户确认优先解决 P1 与迁移测试，论文分类页筛选返回、会议请求状态两项暂缓优化。

- 修复 Backend Agent scholar 投影：机构仅输出 institution、position；Web 的 path 字段保持在原始资料中，不扩展 Agent wire，不修改学者图片展示。
- 搜索与详情 HTTP 回归覆盖机构为 null、空列表、图片为 null 和有效图片地址四种情况，断言严格响应契约以及源 Web profile 未被修改。
- 迁移测试从 ScriptDirectory 获取当前迁移 heads，并直接检查数据库 heads 相等；补验统一来源列与个人 PDF 数量，不再绑定旧 revision 文本。
- 后端完整回归（含只读 Web public）：764 项，595 通过、169 跳过、0 失败。
- 新独立空库 library_fix_d8fc97cc_migration_test：论文库旧数据升级、受保护降级与重新升级往返测试通过。未使用业务库。
- 本机运行服务实测 Agent scholar search（Wei Wang，limit=3）返回 200、3 位学者；取有机构的学者详情返回 200，两条机构记录均仅含 institution、position，严格 wire 校验通过。
- 更新 Backend 与 Admin 容器后，健康检查和 Full smoke 通过。未调用模型或真实支付。
- 当前允许准备 PR 到 dev：已修复发现的 Agent 功能阻断和迁移测试失败；按用户接受的范围，将分类页两项作为已知待优化问题列入 PR。此结论针对开发分支集成，不等同于真实支付上线验收。
- 尚未推送远程或创建 PR。
