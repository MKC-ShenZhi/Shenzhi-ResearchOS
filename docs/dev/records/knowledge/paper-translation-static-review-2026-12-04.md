# 论文翻译第三方服务静态代码专项审查（2026-12-04）

## 审查范围

审查当前 `feat/paper-reading-iteration` 工作树中的百度、有道和 Microsoft Translator 论文翻译实现，覆盖环境配置、Provider 适配器、Backend 服务编排、额度与限流、请求/响应契约以及相关单元测试。初审基于静态代码；随后完成缺陷修复和轻量回归验证。未访问供应商 API，也未读取或记录任何凭据值。审查开始时分支相对 `origin/feat/paper-reading-iteration` ahead 1。

## 结论摘要

复核后确认 3 项缺陷：多段翻译没有复用首段自动检测到的语言；持久化 QPS 槽未按 Provider 隔离；Microsoft 请求字符上限配置为 0 时会被钳成 1。初审关于有道未知错误码导致 500、Microsoft 总请求计数绕过 30,000 上限、占位符恢复失败造成用量账本不一致的判断均不成立：有道调用异常已有通用兜底，翻译文本另有计费字符总量检查，额度账本记录的是供应商实际成功/尝试字符而非 UI 交付状态。

## 修复状态

2026-12-04 已处理上述 3 项：检测出首段源语言后供后续分段使用；新增迁移 `036_provider_translation_qps` 并按 Provider 持久化请求槽；Microsoft 字符上限配置为 0 时回到 6000 默认值。本次重新运行 `tests.test_paper_translation`：29 项通过；此前修复轮次记录的 Backend 全量单测为 681 项通过、135 项跳过。迁移 head 检查为唯一 `036_provider_translation_qps`。需要专用隔离 PostgreSQL URL 的限流并发与迁移往返测试本轮未运行，未做真实供应商调用。

## 发现

### P1：自动源语言检测未应用于后续分段

- 位置：[paper_translation.py](../../../apps/backend/app/services/paper_translation.py#L182)
- 每个分段都把 `request.source_language`（当前契约固定为 `auto`）传给 Provider；只把首段返回的检测语言保存为响应 `source_language`，没有将其用于后续分段。长文本若由多个源语言片段组成，或供应商对分段检测结果不一致，输出可能出现语种误判/不一致；响应却只报告首段语种。百度、有道和 Microsoft 都分别支持传入显式源语言码。
- 修复：首段自动检测后，后续分段复用检测到的语言；回归测试覆盖多段请求。

### P2：Microsoft 请求字符数配置为 0 时退化为 1

- 位置：[config.py](../../../apps/backend/app/core/config.py#L251)
- `_nonnegative_int(..., 6000)` 将显式 `0` 保留为 0，随后 `max(1, ...)` 把单段字符上限设为 1。此值有效但不符合示例中的正向请求上限配置，长文本会被拆成大量单字符分段，并因总期限/队列限制而失败。全请求限制另使用 Provider 计费字符检查，不存在初审所称的绕过。
- 修复：零值回退到默认 6000，并补了配置回归测试。

### P2：数据库 QPS 调度槽跨 Provider 共用

- 位置：[paper_translation_quota.py](../../../apps/backend/app/services/paper_translation_quota.py#L277)
- `reserve_translation_qps_slot` 接收 `provider`，但 `paper_translation_rate_limit` 只有单例 `id=1`，`next_allowed_at` 的读写不含 Provider。结果是百度、有道和 Microsoft 在共享 Backend 数据库时互相限速；某 Provider 的流量会降低其他供应商实际可用 QPS，且每家分别设置的 QPS 值无法独立兑现。分钟字符表虽按 Provider 统计，但请求间隔槽不是。
- 修复：迁移新增 Provider 独立持久化 QPS 槽，预置百度、有道、Microsoft 记录；PostgreSQL 隔离测试增加跨 Provider 不互相等待的断言，但需专用测试数据库配置后才会执行。

## 其他配置/实现观察

- 百度与有道的月度字符上限默认 `0` 表示关闭保护；Microsoft 月度保护默认 1,900,000 且分钟上限默认 30,000。上线前应按实际供应商套餐显式配置百度/有道额度，代码默认值不证明账户限额。
- 限流数据库未配置时退回单进程内存槽，用户级小时/日额度也只存在单实例内存；多实例部署不能获得跨实例保护。Microsoft 因启用正值月度/分钟限额会拒绝无数据库运行，百度/有道则允许此降级。
- 静态配置把百度/有道请求时限分别钳制到 8/30 秒、Microsoft 到 30 秒；Web 请求超时 100 秒，Backend 总期限最多 90 秒，数值关系合理，但未验证实际代理、容器和供应商超时行为。
- 语言选择 UI 目前只展示简体中文和 English；Provider 适配器维护更广的静态语言白名单。真实供应商对语言方向、产品版本和账户权限的支持仍需在线验证。

## 未做验证

未做类型检查、浏览器翻译流程或真实供应商联调。Mock 测试不能验证账户开通、实际额度、服务端 IP 白名单、供应商 API 当前协议行为、论文公式/引文保真率或生产多实例限流效果。部署迁移需在目标数据库执行；隔离 PostgreSQL 并发和迁移往返测试仍待配置专用测试 URL 后验证。
