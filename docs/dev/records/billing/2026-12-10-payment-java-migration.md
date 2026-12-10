# Payment Java 迁移实施记录

> 历史记录：正文描述 2026-12-10 当时状态，不能作为当前编号、seller 校验或验收状态的依据。最终结论见下节。

## 2026-12-11 最终实现与验收（后续修订）

以下结论取代本文历史实施阶段的同名设计；当前实现约定以 [Billing 维护文档](../../../billing/README.md) 为准。

- 两渠道统一沿用持久化业务订单的原始 32 位 UUID；删除未投入使用的 sz_ / Base36 转换、编号版本标记和兼容分支。首次渠道调用前业务订单已提交，创建、重试、查询及通知使用同一编号。
- 支付宝保留 Java 官方 SDK 与 precreate，不配置或传入预期 seller_id，不比对预期收款账号。通知中的实际 seller_id 作为支付事实保存到订单 merchant_id。临时缺 PID 限额、待人工核对流程和提示均已删除，不增加运行模式。
- 支付宝继续执行 RSA2 验签、App ID、订单号、金额、币种、成功状态及交易唯一性校验；主动查单因响应不能独立证明 App ID，仍不可单独入账，不合成渠道字段。微信原有商户/App 校验、验签和解密不变。
- 二维码过期后按原编号、原金额恢复入口；并发恢复按订单行锁串行处理，失败不换号或清空原订单。支付宝过期恢复的真实渠道边界仍待进一步验证，不能将单笔支付成功视为全部生命周期验证通过。
- Web 轮询已有本地订单 GET 接口；SDK 证书算法策略恢复、整数金额精确转换、严格沙箱配置和独立暂停开关保留。
- 本机 Docker 使用运行时 env 和只读密钥挂载；真实凭据、测试账号密码、隧道域名和数据库备份仅在忽略目录中，不进入镜像或版本库。参考仓库与线上服务未修改。
- 用户手动完成支付宝、微信各一笔 0.01 元真实支付。微信通知返回 204，订单 paid/completed；支付宝原订单经此前保存的已验签通知调用现有 confirm/fulfill 恢复为 paid/completed。两笔履约审计各 1 条，未重复下单、付款或直接修改订单状态；原通知审计保留。
- 最终相关检查：Java 10 项、Backend Provider/Billing/Membership 集成 51 项、Web 设置与支付通知 78 项、配置初始化工具 23 项，全部通过且零跳过；类型检查、相关 lint、Docker 构建及服务健康检查通过。集成测试使用隔离数据库和临时密钥，渠道下单使用替身；上述真实付款由用户手动执行。
- 临时通知入口仅开放双渠道通知 POST；正式上线、退款、证书轮换和完整过期/关单生命周期未在本轮全面验收。既有知识库 Web 测试失败已确认存在于迁移前基线，不纳入本轮修复。

## 历史阶段记录（2026-12-10，部分方案已被以上修订取代）

日期：2026-12-10。状态：代码已实现，临时密钥与隔离数据库本地联调通过；未执行真实商户支付验收。

后续安全复审发现与修复、更新后的测试结果和回退步骤见 [支付迁移代码复审记录](2026-12-10-payment-java-review.md)；历史编号和回退约定以复审记录及当前 Billing 维护文档为准。

## 开发基准与工作树

- 从 `feat/plan-management-redesign` 的 `5ff10250` 建立 `feat/payment-java-migration`。
- HEAD 仍为 `5ff10250`；本轮修改尚未提交、未推送、未合并 dev，没有修改 remote。
- 保留原有四个未跟踪文件：支付比较报告、knowledge navigation audit 的 JSON、Markdown 与本地 Python 脚本。
- 三个参考仓库只读；没有导入或修改其商户配置、私钥、业务库或线上服务。
- 已有被忽略的 `apps/payment/server` 本地旧构建产物保留，继续排除 Git 与镜像；Java 不使用该文件。
- 没有修改生产数据库、历史订单金额或用户权益；数据库验证使用单独创建的 loopback `*_test` PostgreSQL 容器。

## 实现架构

```text
Next.js Checkout / 原有专用支付通知入口
  → FastAPI Billing / Payment Provider
    → 认证 HTTP → apps/payment Java 21
       ├─ Alipay SDK：trade.precreate、trade.query、RSA2 通知验签
       └─ WeChat Java SDK：Native、查单、签名验证与 AES-GCM 解密
    ← 统一事实 → FastAPI 核对订单 → 持久化付款 → 原有幂等权益履约
```

Payment 使用 JDK HTTP Server、Maven、官方 SDK，不依赖 Spring、业务数据库或独立运行基础设施。
支付宝锁定 `alipay-sdk-java:4.40.272.ALL`，微信锁定 `wechatpay-java:0.2.17`。
连接超时 5 秒、渠道读取超时 15 秒、Backend 请求超时 20 秒；服务有请求体、并发和 HTTP 时间限制。
商户配置启用失败时拒绝启动；渠道默认关闭，仍强制要求内部 token。错误不回显 SDK 原始异常、签名或凭据。

## 主要文件

| 类别 | 文件／目录 | 实际内容 |
|---|---|---|
| 新增 | `apps/payment/pom.xml`、`src/main/java/cn/shenzhi/payment/` | Java 工程、认证 HTTP、渠道 SDK、统一事实、配置与订单号转换 |
| 新增 | `apps/payment/src/test/java/cn/shenzhi/payment/GatewayTest.java` | 临时密钥、真实通知验签解密、Mock SDK HTTP、状态和内部接口测试 |
| 新增 | `apps/payment/README.md`、`prepare-test-env.py` | 构建说明、独立临时测试密钥生成 |
| 新增 | `apps/backend/app/integrations/payment/client.py` | 双渠道内部 HTTP Client |
| 修改 | Backend `alipay.py`、`wechat.py` | 保留原类名和 Provider 方法，统一委托内部 Client |
| 修改 | Backend 支付／Billing 测试 | 原始通知、商户变更、错误金额、双渠道真实 Java 通知及重复履约 |
| 修改 | `checkout-dialog.tsx`、`subscription-panel.tsx`、`billing-state.ts` | 双渠道选择、二维码、状态查询、旧入口恢复与错误提示 |
| 新增 | `payment-code.tsx` | 复用已有 qrcode 依赖，提取原二维码渲染逻辑 |
| 修改 | `apps/payment/Dockerfile`、Compose、env 模板、prepare-env 及测试 | Java 构建、非 root、健康检查、配置职责迁移 |
| 修改 | Billing、架构、部署、Docker 维护文档 | 当前接口、配置、历史订单与上线条件 |
| 删除 | Payment `cmd/server/main.go`、`internal/payment/*.go`、`go.mod`、`go.sum` | 被替代的 Go 实现及 SDK |
| 删除依赖 | Backend `pyproject.toml`、`uv.lock` | 支付宝 Python SDK 及其独占 rsa／pyasn1 依赖；保留原包源和其他版本 |

Billing Service、套餐页面结构、Policy／SKU／订阅业务实现未重构。测试建库夹具补上已存在的
`032_plan_management_and_skus`，否则合并基准的模型会查询不存在的 auto_rollout／SKU 字段。

## Abyter 实际复用与配置映射

复用了 `PaymentUtil.alipay()` 的 `AlipayTradePrecreateRequest/Model`、notify_url、qr_code 接入方式；
复用了微信 Native 请求字段、商户 API 私钥／证书序列号／API v3 密钥组合和二维码返回方式。
采用当前官方 Java SDK 统一处理微信 HTTP 签名与响应验证；没有复制旧版本 Spring 依赖或支付业务体系。
旧项目整数元格式化、整元乘 100、直接解密而缺少完整验签、响应打印、classpath 私钥加载均未照搬。

| Abyter 历史字段／加载点 | 新 Payment 配置 | 说明 |
|---|---|---|
| `Alipay.appid` | ALIPAY_APP_ID | Backend 同时保留身份快照配置 |
| `Alipay.privateKey` | ALIPAY_PRIVATE_KEY_FILE | 运行时应用 RSA 私钥文件；要求 PKCS#8 |
| `Alipay.publicKey` | ALIPAY_PUBLIC_KEY_FILE | 支付宝平台验签公钥，非应用自身公钥 |
| `Alipay.url` | ALIPAY_SANDBOX | 仅选择官方沙箱／正式网关，不导入历史任意 URL |
| `Alipay.notifyUrl` | ALIPAY_NOTIFY_URL | 深知专用公共 HTTPS 通知路径 |
| 旧实现缺少强制收款身份校验 | ALIPAY_SELLER_ID | 必须由授权负责人确认；不能从本地配置伪造查询事实 |
| `Wechat.appid` | WECHAT_APP_ID | Backend 同时保留身份配置 |
| `Wechat.commercialNo` | WECHAT_MCH_ID | 商户号 |
| `Wechat.certSerial` | WECHAT_CERT_SERIAL | 商户 API 证书序列号 |
| `wechat/apiclient_key.pem` | WECHAT_PRIVATE_KEY_FILE | 改为镜像外只读挂载 |
| `Wechat.secretKey` | WECHAT_API_V3_KEY | 32 字节 API v3 密钥；不是 OAuth secret |
| `Wechat.nativeUrl` | 官方 SDK Native 方法 | 不复制历史地址 |
| `Wechat.notifyUrl` | WECHAT_NOTIFY_URL | 深知独立回调，禁止覆盖参考业务配置 |
| 平台证书管理 | 自动平台证书／WECHAT_PUBLIC_KEY_ID + WECHAT_PUBLIC_KEY_FILE | 支持两种验签模式；离线测试使用临时公钥 |

新增内部配置为 PAYMENT_SERVICE_TOKEN、Backend 的 PAYMENT_SERVICE_URL，以及两渠道显式 ENABLED 开关。
完整脱敏清单见 `docs/billing/README.md` 和 Payment `.env.example`。
仅分析了字段、加载逻辑和格式；未验证历史密钥真实性或商户授权，没有复制、输出或使用真实凭据。
初始化工具只配对身份和内部 token，不自动复制或启用商户密钥；原生 `.env` 保留不动。

## Backend 与 Payment 契约

- 原 Provider 的 `create_order(order)`、`query_order(order)`、`verify_notification(body, headers)` 保留；Mock 不变。
- `POST /internal/{alipay,wechat}/orders`：order_id、整数分 amount、CNY currency、description、app_id、merchant_id、legacy。
- Payment 下单前核验请求商户与自身配置一致，防止两端配置漂移后向错误商户创建交易。
- 创建返回 `{kind: "qr", code_url, gateway: "java-v1"}`；旧编号返回 java-legacy。
- `GET /internal/{channel}/orders/{id}`，历史号使用 `?legacy=true`；未找到返回 JSON null。
- `POST /internal/{channel}/verify-notification` 保留原始 body；微信透传必要签名 Header，内部 Authorization 始终覆盖为专用 token。
- 事实字段为 order_id、transaction_id、amount、currency、merchant_id、app_id、status。
- 状态仅 paid/pending/closed；退款、PAYERROR、未知状态拒绝，不能入账。
- Backend 保留原有渠道／模式／金额／币种／商户／App 检查及付款、履约分离事务，不信任浏览器动作或轮询结果作为付款事实。
- 健康端点 `GET /health` 不要求 token；所有内部业务接口要求 Bearer token。

支付宝 SDK 查询仍缺少可同时证明 App／seller 的返回字段，已直接检查锁定 jar 的响应模型。
即使 SDK 验证响应签名，也返回 `PAYMENT_QUERY_IDENTITY_UNVERIFIED` (409)，不伪造身份、不自动补单。
通知提供真实 app_id／seller_id 并通过验签后才可确认付款。

## Java Payment 检查

`mvn verify`：6 项聚合测试全部通过。包含真实临时 RSA2 通知验签、重复字段／篡改／错商户／错 App／
非 CNY 拒绝，微信真实签名与 AES-GCM 解密、错误解密密钥、非成功通知拒绝。
Mock SDK HTTP 验证 Native 整数分／CNY／商户／App／回调／新交易号，查单 paid/pending/closed 与错误状态区分。
支付宝 precreate 验证精确 1.23 元、收款 seller 和编号；查单不提供可信身份时明确失败。
内部 HTTP 验证健康、认证、原始 body、无效金额、禁用渠道。订单号边界和分金额异常均覆盖。

## Backend 与本地跨服务检查

`tests.test_payment_providers`、`test_billing_postgres`、`test_billing_membership`、
`test_agent_entitlements`、`test_admin_console`、`test_admin_audit_accounts`：64 项全部通过，无跳过。
使用独立测试 PostgreSQL；双渠道通知由 FastAPI 经真实 HTTP 调用最终 Java 镜像验签／解密。
包含有效签名但金额不符时拒绝、订单保持 pending，正常通知付款／履约成功，重复通知只生成一次权益审计。
渠道交易创建使用测试替身；没有向官方支付平台创建或查询真实交易。
Mock、订阅续费／升级、权益限制、Agent 授权及管理审计回归通过。
最终镜像重建后另复核 5 项双渠道通知／升级关键用例，全部通过；支付宝配置同时在启动时校验 RSA 密钥格式和至少 2048 位长度。

## Web 检查

- 类型检查、支付组件 ESLint、Next.js 生产构建通过。
- 设置页与公共通知相关测试：76 项全部通过，覆盖渠道选择、原订单恢复、双渠道二维码、旧 redirect、模态焦点与请求阻断。
- 全量 Web 测试：597 项，589 通过，8 项知识库相关失败；本轮未修改这些失败涉及的知识库实现与测试。
  失败涉及摘要阅读／翻译／分享／引用／语言选择器及 scholar Mock 数据隔离，未扩大本轮范围修复。
- 未进行登录后真实浏览器扫码视觉验收；二维码和交互完成组件测试与生产编译验证。

## Docker 与配置检查

实际 Dockerfile 构建成功，保留 payment 服务名、构建路径和内部 8090。
最终镜像双渠道测试配置启动健康，运行 UID/GID 65532；默认关闭渠道、不提供商户配置时也健康。
缺少内部 token 时启动失败。Compose full + dev `config --quiet` 通过，不更新既有 Compose 服务。
环境初始化工具 23 项测试全部通过；确认支付宝身份配对、默认不启用、不复制真实密钥、旧 Backend SDK 配置退出。
旧 Go／Python SDK 运行代码和有效文档引用已清理；历史记录保留。

## 尚未完成与真实联调前置条件

未完成：真实商户权限与凭据验证、官方沙箱／正式 precreate 和 Native 下单、钱包扫码、
官方查单响应、微信自动平台证书真实下载／轮换、公共 HTTPS 通知可达、真实服务器 Compose 部署及浏览器视觉验收。
因此“代码实现”和“隔离本地联调”通过，不代表“真实支付验证”或正式收款上线验收完成。

必须先取得商户负责人授权，确认应用／商户绑定、支付宝当面付与微信 Native 产品权限、测试金额与操作人、
有效密钥及平台验签材料、运行用户最小文件权限、与专知隔离的深知通知域名和路径。
仅在批准环境注入真实配置，先沙箱／受控测试，再逐项验收；不自动访问生产库或修改专知服务。

## 已知限制与回退

- 支付宝主动查单无法满足当前严格收款身份校验，付款确认依赖可信异步通知。
- 渠道二维码过期后的再次预下单／关闭策略尚需受控验证；当前恢复已保存入口，不重写旧订单金额或渠道。
- 历史入口遗失、旧商户配置不再可用或请求成功但入口未持久化的订单，需要可信通知或人工核查，不能跨商户接管。
- 新号为 sz_ + UUID 整数 base36，最长 28 位；通知兼容原始 32 位 UUID，Backend 仍核对本地完整事实。
- 没有退款、自动对账或支付运营后台；用户明确排除的套餐价格、SKU 复用、Policy 与权益快照问题未处理。
- 回退基准为 `5ff10250`，保留原镜像与受控 env 备份，协调回退 Backend／Payment／配置；不回滚订单或权益数据。
- 新 sz_ 交易产生后不能直接切回不认识新号的旧 Go 服务。先停止新下单并保留 Java 处理在途通知，
  或先为回退版本补齐编号兼容，再切换。此限制已同步维护文档。

本次创建的两个 Payment 测试容器、隔离 PostgreSQL 容器及其匿名数据卷已清理；既有 Compose 容器保留不动。
构建镜像 `shenzhi/payment:java-migration-test` 与忽略目录中的本地测试日志保留供复核。
