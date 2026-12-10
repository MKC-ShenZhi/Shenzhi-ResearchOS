# 消息 Block 场景命名与问答内容

保留全部 11 个有效展示及异常校验场景，不修改生产 Agent、Backend 或 Web 渲染逻辑。

| 文件 | 本轮用途 |
| --- | --- |
| tests/e2e/agent-message-blocks/mock_agent.py | SCENARIOS 集中管理可读标题、用户问题及六种异常旧正文；有效回答补充 Transformer 结构解读、流策略论文推荐理由和阅读重点；移除无意义的统一 final_text；论文背景来源改用真实书目，保持引用编号测试。 |
| tests/e2e/agent-message-blocks/fixtures.py | 会话名称、问题和预览标签复用场景定义，全部 11 个场景都提供手动入口。 |
| tests/e2e/agent-message-blocks/test_message_blocks.py | 验证全部场景标题、问题、入口，以及六种不同的兜底正文经过真实 Backend SSE 与历史读取保持一致。 |
| tests/e2e/agent-message-blocks/README.md | 更新场景名称、预设问答说明、异常兜底的实际生成边界。 |
| 本文件 | 文件用途与验证记录。 |

科研问答由 fixture 预先编写，配合原图片和论文元数据演示。测试服务、模型配置、元数据和 README 保留 Mock 标识，不生成假模型调用或检索日志。六类异常说明由预设 final_text 提供，并非 Backend 新增自动诊断；生产 Backend 仍按现有契约拒绝非法 message，保留原有正文通道。

验证：复用已有测试类，在独立 Mock/Backend 进程中执行标题/问题/预览、ImageBlock 字段、PaperCard 字段及异常拒绝/兜底四项集成测试，4 tests OK（3.833 秒），git diff --check 通过。运行中的用户 Next 服务占用既有构建目录，本轮未另启 Next 或停止用户服务，因此没有重跑浏览器用例。无真实 LLM、检索或数据库调用。

新会话名称及预设内容需要重启当前 fixtures.py --serve 进程后加载。未暂存、提交或移动 Git HEAD，用户两个 Docker JSON 文件未动。
