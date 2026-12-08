# 论文翻译服务专项整改记录（2026-12-04）

## 范围

依据 `shenzhi-ChatGPT对话/深知论文翻译服务专项代码核验报告.pdf` 对本地 `feat/paper-reading-iteration` 工作树实施代码整改。本轮未提交、未推送，也未调用真实百度翻译账户。

## 本地改动

- Backend 为整次分段翻译增加最多 90 秒的时限；Web 翻译请求使用独立 100 秒超时，通用请求默认值不变。
- 配置百度全局 QPS、队列等待上限、每用户每小时次数及每日字符额度；PostgreSQL 速率槽使用 `clock_timestamp()`。
- 新增迁移 `034_translation_attempt_usage`，记录预留、已尝试和已确认成功的字符数。调用前先持久化尝试量；超时、取消或进程中断时对已尝试字符保守计量。新增迁移测试覆盖旧记录升级及回退；回退到旧 schema 时把不确定状态按完整预留量保守记录。
- 语言代码改为白名单，新增报告中列出的百度专项错误码映射，并区分供应商单次长度错误与用户操作上限。
- Web 对相同在途翻译去重；缓存及结果保留原始选段身份；账号切换时清除页面译文状态。
- Docker Backend 配置模板补齐翻译参数；账号注销删除用户翻译用量；现有周期清理任务按 1 天保留窗口全局清理记录。
- 新增翻译服务工程说明及隔离 PostgreSQL 配额/QPS 测试。

## 检查结果

- `uv run --no-sync alembic heads`：唯一 head 为 `034_translation_attempt_usage`。
- 使用独立、临时的 loopback PostgreSQL 集群和专用空数据库实际运行迁移往返测试、保留期清理、10 路并发配额竞争、结算及全局 QPS 测试，均通过。测试发现迁移测试在关闭 `asyncio.run()` 事件循环前没有释放全局异步引擎；已补上释放并重跑，asyncpg 连接关闭告警消失。
- 验收使用的临时 PostgreSQL 服务已停止。执行环境策略拒绝递归删除其临时数据目录，因此该目录仍留在 Windows 临时目录；此目录不含用户业务数据库。
- 在同一隔离集群升级到 head 后实际运行 `tests.test_account_deletion_persistence`，通过；覆盖翻译用量删除、其他用户数据保留和重复注销。
- 在独立迁移到 head 的隔离数据库上运行 Agent PostgreSQL 回归：`tests.test_agent_persistence`、`tests.test_agent_uploads`、`tests.test_agent_message_postgres` 共 20 项通过，覆盖会话幂等与租约恢复、上传所有者隔离、JSONB 消息持久化/重连/重放及迁移。
- Backend 完整 unittest 发现集：664 项运行，529 项通过、135 项按测试自身条件跳过，整体通过。包括 Agent API、会话与 SSE 等测试；数据库集成跳过项不由该结果代替，专项隔离 PostgreSQL 证据见上。
- Web `npm test`：新增 Hook 行为测试后 551 项通过、0 失败。新增测试通过 React DOM 实际挂载 Hook，覆盖同请求去重、请求文本裁剪与原文身份、取消后的迟到响应丢弃、账号切换后的取消/缓存隔离；页面组合层仍有源码契约断言，真实浏览器交互仍需验收。
- 使用 Codex 隔离 IAB 在本地 3000 端口实际打开论文详情页（874×720 视口），确认标题/摘要和翻译模式控件可见；未登录点击“中文”后页面提示登录并继续显示原文。浏览器未记录错误或警告。此用例未调用翻译 Backend 或百度服务。首页的 Agent 配置请求返回 503“Agent 服务暂不可用”，且本机 18101 端口没有 Agent 监听；该项是未启动 Agent Runtime 的运行环境限制，不能由 mock/数据库测试替代。
- Web `npm run typecheck`、论文翻译相关 ESLint、测试 TypeScript 编译均通过。`git diff --check` 通过。
- 所有改动仍在本地 `feat/paper-reading-iteration` 工作树，未合并 `dev`、未提交、未推送。

## 尚未验收

真实百度 API / 公式占位符保真率、登录状态下的翻译完整流程浏览器验收未完成。Agent 会话、上传和消息数据库回归已在隔离 PostgreSQL 通过，但 Agent 其余依赖数据库的 Backend 集成项仍未全量跑完。真实百度调用未执行，因为本地没有本轮授权的凭据与调用预算。供应商控制台的实际额度仍需确认后才能确定生产 QPS；本地安全默认值不代表账户配额。翻译开关应保持关闭，直到供应商联调与论文质量验证有实测证据。
