# 论文翻译服务

## 调用边界

论文摘要与选段翻译由 Web Feature 调用 Backend `POST /api/v1/papers/{paper_id}/translation`，Backend Service 按所选供应商的单段字符限制切分文本，并通过统一 Provider 接口调用百度或有道文本翻译。供应商由 Backend 环境变量选择，前端不提供切换入口。此链路独立于 Agent Runtime，不使用 Agent Task、模型授权或 Agent 配额。

## Backend 配置

在 Backend 运行环境配置以下值。Docker Compose 部署使用 `infra/docker/env/backend.env`，模板为同目录的 `backend.env.example`。密钥只放在真实 Backend 环境中。

| 环境变量 | 默认值 | 用途 |
| --- | --- | --- |
| `PAPER_TRANSLATION_ENABLED` | `false` | 功能开关 |
| `PAPER_TRANSLATION_PROVIDER` | `baidu` | Provider 选择 |
| `BAIDU_TRANSLATION_APP_ID` | 空 | 百度应用 ID |
| `BAIDU_TRANSLATION_API_KEY` | 空 | 服务端 API Key |
| `BAIDU_TRANSLATION_MODEL_TYPE` | `nmt` | `nmt` 或 `llm` |
| `BAIDU_TRANSLATION_TIMEOUT_SECONDS` | `8` | 单段调用超时；最大 8 秒 |
| `BAIDU_TRANSLATION_MAX_REQUEST_CHARS` | `6000` | 单个供应商请求上限；最大 6000 |
| `BAIDU_TRANSLATION_USE_TERMINOLOGY` | `false` | 供应商术语干预开关 |
| `YOUDAO_TRANSLATION_APP_KEY` | 空 | 有道应用 ID，仅 `PAPER_TRANSLATION_PROVIDER=youdao` 时需要 |
| `YOUDAO_TRANSLATION_APP_SECRET` | 空 | 有道应用密钥，仅保存在 Backend 环境 |
| `YOUDAO_TRANSLATION_TIMEOUT_SECONDS` | `15` | 有道单段调用超时；最大 30 秒 |
| `YOUDAO_TRANSLATION_MAX_REQUEST_CHARS` | `5000` | 项目设置的有道单段请求上限；最大 6000，不代表官方账户上限 |
| `YOUDAO_TRANSLATION_QPS` | `1` | 有道全局请求速率；最大 20 QPS，应按账户额度配置 |
| `YOUDAO_TRANSLATION_DOMAIN` | `general` | 有道领域翻译：`general`、`computers`、`medicine`、`finance` 或 `game`；非通用领域目前仅支持中英互译，需先在控制台开通 |
| `YOUDAO_TRANSLATION_VOCAB_ID` | 空 | 可选的有道术语表 ID；可用语种方向以控制台词表配置为准 |
| `PAPER_TRANSLATION_TOTAL_TIMEOUT_SECONDS` | `90` | 整次切分翻译期限；最大 90 秒 |
| `BAIDU_TRANSLATION_QPS` | `1` | 百度全局请求速率；最大 20 QPS，应按账户额度配置 |
| `PAPER_TRANSLATION_MAX_QUEUE_SECONDS` | `2` | 等待全局速率槽位的最长时间；最大 30 秒 |
| `PAPER_TRANSLATION_HOURLY_REQUEST_LIMIT` | `10` | 每用户每小时操作次数；最大 1,000 |
| `PAPER_TRANSLATION_DAILY_CHARACTER_LIMIT` | `30000` | 每用户每日供应商字符量；最大 30,000 |

单次用户操作上限为 30,000 个字符；超过供应商单段上限的文本会切分。总期限覆盖排队、配额记录、供应商调用和结果还原。Web 翻译 Client 使用 100 秒请求上限，略长于 Backend 可配置的 90 秒最大期限。

`PAPER_TRANSLATION_PROVIDER` 允许 `baidu`（默认）或 `youdao`。配置为 `youdao` 后，Backend 仅构造有道 Provider；若有道凭据缺失则返回未配置错误，不会回退调用百度。更改 Backend 环境变量后需重启 Backend。百度既有环境变量继续有效。有道采用 v3 SHA-256 签名和固定 HTTPS endpoint `https://openapi.youdao.com/api`；语言代码、领域选项、术语表和响应业务错误在有道适配器内处理。页面预设目标语言取百度与有道共同支持的常用语种；是否支持具体语种方向仍以服务返回为准。

当前 PostgreSQL 用量表管理的是用户级小时请求数与每日字符量，按预留、已尝试、已成功状态结算；并未按供应商或月度账期记录第三方账单额度。QPS 槽是百度、有道共享的全局节流槽。项目字符计数是发往 Provider 的 Python Unicode 字符数估算，不保证与供应商账单口径相同。

## 用量与失败语义

迁移 `032`、`033`、`034` 建立跨 Backend 实例共享的预留、速率槽位和字符状态。用量记录区分预留字符、已尝试字符、已确认成功字符及状态。供应商派发前先持久化尝试字符；供应商超时或进程中断时，结果未知的已派发文本按已尝试处理，避免自动退款后重复消耗供应商额度。成功字符在响应确认后更新。未派发字符失败时退回；取消或整次超时会等待配额结算完成。降级到旧 schema 时，旧结构无法表示部分/未知用量，迁移会将 `attempted` 行按完整预留字符转为 `succeeded`，保持额度核算保守。

使用 PostgreSQL 时，全局 QPS 槽位由单例行锁和 `clock_timestamp()` 协调。未配置数据库时的配额和速率控制只在 Backend 进程内有效，不适合作为多实例生产保障。

注销账号时删除该用户的翻译用量。全局维护任务在记录超过 1 天后清除；它与其他推荐/行为记录清理共用 `purge_expired`。自动周期由 `BACKGROUND_JOBS_ENABLED=true` 的 Backend 调度器执行；也可通过已有维护接口或 `python -m app.services.recommendation.maintenance` 手动触发。

## 验收边界

单元测试和 MockTransport 可验证协议构造、错误处理、分段、状态结算及界面行为，但不能证明真实供应商账户额度、公式占位符在供应商侧的保真率或生产网络行为。真实供应商联调和浏览器手工交互仍需分别取得实际运行证据。PostgreSQL 配额/全局 QPS 测试使用 `SHENZHI_PAPER_TRANSLATION_QUOTA_TEST_URL`，迁移往返使用 `SHENZHI_PAPER_TRANSLATION_MIGRATION_TEST_URL`；两者都要求显式提供本机 loopback 且名称以 `_migration_test` 结尾的独立空数据库，不读取普通 `CHAT_DATABASE_URL`。
