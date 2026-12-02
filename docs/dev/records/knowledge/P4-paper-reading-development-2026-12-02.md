# P4 论文专注阅读与音频导读开发记录

## 开发基线

- 分支：`feat/paper-reading-iteration`
- P4 代码已提交至 `692aab3d`；本记录描述该提交中的实现。
- 后续本地修订尚未提交或推送，结果见 `P3-P4-local-validation-2026-12-02.md`。
- 本记录仅描述 P4 代码开发，不代表真实 TTS、Agent 或浏览器端到端验收通过。

## 已实现

### P4.1 专注阅读

- `PaperDetailPage` 独立持有 `focusReading`，不复用 Assistant 折叠状态。
- 专注时隐藏移动端面板切换条、Assistant、分隔条和展开占位；PDF 阅读器与右侧功能保持挂载，沿用已有宽度变化滚动锚点恢复机制。
- 顶栏提供进入/退出按钮；Escape 先交给选区工具条或翻译浮卡，下一层才退出专注。退出时恢复进入前移动端面板。
- 专注阅读中提供顶栏音频入口，可退出专注并打开论文信息中的音频导读区域。

### P4.2 导读稿

- 新增论文导读 Prompt 与 Hook，复用 `streamAgentRun` 并明确要求 Agent 调用现有 `read_paper`。
- 请求要求普通话口播、3–5 分钟、约 800–1400 中文字符，避免伪造实验/图表信息并说明读取范围。
- 只有 Agent `done` 且返回非空文本才生成完整稿；流式部分不开放给 TTS。论文切换、账号切换和卸载时中止任务。

### P4.3 Backend TTS 契约

- 新增登录保护的 `POST /api/v1/papers/{paper_id}/audio-guide/speech`，返回 MP3 二进制并禁用缓存。
- 请求 Schema 禁止额外字段、拒绝空白稿并限制 12,000 字符；服务层限制 60 秒 Provider 调用和 20 MiB 返回音频。
- 新增供应商中立 `TTSProvider` 接口。当前只接 `UnconfiguredTTSProvider`，明确返回 503；未添加供应商 URL、密钥、模型、环境变量或数据库持久化。

### P4.4 前端播放器与整合

- 论文信息面板增加音频导读入口，维持原右侧四个一级标签。
- 新增 Web Backend 二进制客户端 `apiBlob`，复用身份初始化、账号预期头和错误处理；BFF 原有响应体流转发可透传音频。
- 导读稿完成后可请求合成；使用 Blob URL 和原生 Audio，提供播放/暂停/继续、进度和倍速。切换论文/账户或卸载时取消任务、释放音频和 revoke URL。TTS 失败保留已完成稿件，允许只重试合成。

## 轻量检查与未完成验收

- `corepack pnpm run typecheck`：最终页面、音频和状态集成收尾后通过。
- `git diff --check`：通过；未发现空白错误。
- Backend 新增音频单元检查：3 项通过（由实现该模块的子任务执行）。
- 没有执行真实 TTS、真实 Agent PDF 读取、桌面/移动浏览器全流程或全仓回归。TTS Provider 需要后续选定供应商后再写具体适配器；当前 API 会如实提示未配置。

