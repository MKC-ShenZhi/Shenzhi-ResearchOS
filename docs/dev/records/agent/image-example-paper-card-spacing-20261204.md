# 正常图片示例扩充与论文卡片间距

| 文件 | 本轮用途 |
| --- | --- |
| tests/e2e/agent-message-blocks/mock_agent.py | 仅扩充 image 正常场景的图前引导和图后正文：词嵌入、位置编码、编码器、解码器、交叉注意力、对照表、翻译示例及训练/生成区别。 |
| apps/web/features/agent-chat/components/blocks/entities/paper-entity-card.tsx | 卡片局部取消角标的向上偏移并增加标题行高，避免遮挡换行标题；详情入口上方增加浅灰细线和 8px 留白，保留最大 36rem 宽度及紧凑布局。 |
| docs/agent/message-blocks.md | 同步论文卡片角标和分隔线的现行展示规则。 |
| 本文件 | 文件用途及验证记录。 |

与开始本轮时用户暂存的 mock_agent.py 对比，SCENARIOS 完全相同，其余 10 个场景的 message_fixture、final_text_fixture 完全相同；正常图片字段、References 也保持不变，仅增加正常场景正文。没有修改真实 Agent Prompt、Loop、协议或其他 Block 的角标样式。

验证：

- 既有 Mock → Backend 图片及论文 HTTP/SSE/历史两项集成测试通过（2.618 秒）。
- 复用用户已有 3311 端口 Web，在隔离临时浏览器中验证 1280px 和 420px 视口：标题文字与引用角标的实际矩形无重叠，引用目标存在；详情区域分隔线 1px、线下留白 8px，卡片宽度分别为 576px 和约 345px。
- 组件 ESLint、TypeScript（tsconfig.e2e.json）与 git diff --check 通过。

没有停止用户正在运行的服务，没有暂存、提交或改变 Git 指针；保留用户已有暂存内容及进程生命周期相关改动。预设正文由 Python 服务加载，新正文需重启测试服务后在新预置会话查看；卡片样式可通过 Next 热更新或刷新查看。

## 后续论文卡片展示调整

- paper-entity-card.tsx：移除顶部「论文」标签；引用外层改为正常参与行高的上标布局，数字使用普通字重，保留内部 sup 的静态定位，避免重复抬升。分隔线、详情入口和紧凑宽度保留。
- docs/agent/message-blocks.md：同步无标签、标题末尾右上方角标的现行约定；本记录补充验证结果。

复用运行中的 Web，在 1280px 和 420px 视口测量：角标均位于标题最后一行右侧，中心比文字中心高约 4.16px，与标题文字无重叠；「论文」标签不存在，1px 分隔线保留，点击角标定位到 reference-2。ESLint、TypeScript 及 git diff --check 通过。本次不修改 Mock 正文或共享角标组件，无需重启 Python 服务。
