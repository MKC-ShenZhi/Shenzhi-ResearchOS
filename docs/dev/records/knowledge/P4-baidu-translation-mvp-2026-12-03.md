# P4 百度翻译最小可用版本开发记录

## 目标与范围

打通论文摘要和 PDF 选段的按需翻译调用链，默认目标语言为简体中文，翻译供应商由 Backend 调用。沿用现有论文阅读 UI、同源 BFF、登录身份和译文锚点/笔记数据结构，不经 Agent。

首版支持单次最多 6000 字符、8 秒供应商超时；默认使用百度 NMT，可通过 Backend 环境变量切换 LLM。当前按百度返回完整响应，不做分段、流式、公式保护或译文质量校验。每用户每小时 10 次、每日 30,000 字符的限制目前由单 Backend 进程内存执行，不能替代多实例部署的共享额度控制。

## 接入契约

- Backend：`POST /api/v1/papers/{paper_id}/translation`，仅允许登录用户。
- 请求：`source_text`、`source_language`（首版 `auto`）、`target_language`、`source`（`selection` / `abstract`）。
- 百度适配：`https://fanyi-api.baidu.com/ait/api/aiTextTranslate`，JSON 请求，Bearer API Key，`appid` 放在请求体；NMT 不发送学术 `reference`，LLM 才发送。
- 百度响应：读取 `trans_result[].dst`，并检查业务错误码；前端经 `apiJson` 和现有 BFF 访问 Backend。
- 默认关闭功能开关。百度 App ID 和 API Key 只能配置在 Backend 环境中，不能进入 Web 或仓库。

接口形状按《深知 Shenzhi-ResearchOS：百度翻译 API 接入开发规划》中的接口约定实现。规划引用的独立 API 文档 TXT 不在对话目录，因此精确供应商契约仍需在真实联调前复核。

## 代码落点

- Backend 配置：`apps/backend/app/core/config.py`、`apps/backend/.env.example`
- Provider 中立接口和百度适配器：`apps/backend/app/integrations/translation/`
- 业务、Schema、路由：`apps/backend/app/services/paper_translation.py`、`apps/backend/app/schemas/paper_translation.py`、`apps/backend/app/api/paper_translation.py`
- 应用生命周期：`apps/backend/app/main.py`
- Web API 和请求状态：`apps/web/clients/backend/paper-translation.ts`、`apps/web/features/papers/[id]/use-paper-translation.ts`、`apps/web/features/papers/[id]/PaperDetailPage.tsx`

## 后续全面适配

1. 复核百度正式文档中的 API Key 请求与返回契约并做真实供应商联调。
2. 增加安全分段和部分失败处理；NMT 公式、引用和标记保护需结合百度 `tag_handling` 能力实现与验证。
3. 把内存额度限制迁移到可跨进程共享的存储，并补充全局 QPS 管理和缓存策略。
4. 完善语言名称/代码映射、供应商选择与错误码映射。
5. 增加 Provider mock、API 与 Web 行为覆盖，进行论文选段/摘要和账号切换验收。

## 本轮验证边界

本轮只做静态检查，没有运行测试套件、构建或真实百度 API 请求。Backend `.env` 中尚无翻译配置，因此真实译文仍需在服务端配置凭据并开启功能后才能验收。
