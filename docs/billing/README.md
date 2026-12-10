# Billing & Subscription Phase 1

核心业务在 FastAPI，Web 只负责设置页、Better Auth 身份转发与原始支付通知转发。
支付宝 precreate、微信 Native 的 SDK 调用、响应验签和通知验签／解密统一由独立 Java Payment 服务完成。
Payment 无数据库，不识别用户，不分配权益，Compose 不发布其宿主端口。

## 订单、订阅与权益

`app/services/billing/catalog.py` 集中定义 Basic / Pro / Research 商业配置，与 Agent Policy 分离。
Basic 为 0 元、永久免费，不创建订单；Pro 为 19.90 元（1990 分）/ 自然月，Research 为 49.90 元（4990 分）/ 自然月，CNY。当前为支付宝沙盒演示价格，不代表未来正式售价；前端只展示 Backend Catalog 返回的价格。
购买与续费增加一个上海自然月，目标月份没有对应日期取月末；历史订单快照中的 `duration_days=30` 仍按固定 30 天履约。
正式收款前必须审定并修改该配置；本次不启用正式商业收款，没有商品后台或折扣系统。
只允许购买 Admin 已发布、approved 且非 test_only 的正式 Policy。

`billing_orders` 保存用户、套餐/价格/周期快照、Policy Revision、金额（整数分）、币种、渠道、
Mock/live 模式、商户/App 身份、第三方交易号、支付信息与创建/支付/履约时间。
支付状态 `pending / paid / closed` 与履约状态 `pending / completed` 分开存储。
`channel + mode + transaction_id` 唯一；每个订单的权益审计操作 ID 为 `billing:<order_id>`。

支付入口创建/恢复在订单行锁内串行执行有超时上限的渠道调用，查询在确认事务外执行。SDK 验证后的事实必须匹配本地订单号、金额、币种、
渠道、模式和 App；微信额外匹配固定商户号，支付宝仅记录实际收款方。支付确认先单独持久化；随后在另一事务中一起提交权益、有效期、审计与履约标记。
订单行锁及与 Admin 共用的初始分配/发布锁防止重复通知、并发续费重复发放。
创建订单在同一事务锁内检查本人全部待支付及已支付待履约订单：不同套餐返回
`UNFINISHED_ORDER_PLAN_CONFLICT`，同套餐重复 checkout 复用已有待支付订单及原支付渠道。
已支付待履约订单始终保留，并阻止再次下单；应先查询／重试履约，避免重复付款。
履约失败会回滚权益事务，保留 paid/pending；业务拒绝原因保存在订单中。
意外异常同样保留已提交支付，通知返回非成功使渠道重试；用户也可以安全重试履约。

订阅直接使用 `agent_owner_entitlements`，不增加平行的订阅授权系统：

- `expires_at` 可空；NULL 表示现有长期权益。迁移不使历史权益过期。
- `source` 仅用于审计（admin / billing / registration / expiry），不作为购买限制。
- 邮箱及 OAuth 首次注册幂等初始化永久 Basic，未发布或 Backend 暂不可用不阻止注册；历史缺失通过 Admin `initialize_only` 补齐。已有权益、停用及异常记录不被初始化覆盖。
- Basic／无权益可购买 Pro 或 Research；有限期 Pro／Research 可同档续费，从 `max(履约时间, 原到期时间)` 加一个自然月。首次购买从实际履约生效时间加一个自然月。
- 有效高级权益支持同套餐续费；有限期 Pro 可差价升级至 Research，管理员赠予的 Pro 同样适用。Research 不支持主动降级。
- 历史永久 Pro／Research 不自动改动，购买返回 `LEGACY_PERMANENT_ENTITLEMENT_REQUIRES_ADMIN`，由管理员明确设置有限期。
- 有效期内续费固定当前 Policy Revision；新的发布不会在续费时悄悄切换已有任务的 Policy。
- 已到期高级权益在订阅查询／关键授权入口按需回落正式 Basic。未关闭 Grant 时保留到期状态及待排空原因，拒绝新高级授权，后续可重试；不新建调度器。Basic 未发布、原权益异常、管理员停用时不静默覆盖。
- Admin 显式 assign 使用原来的发布校验/预览/审计：Basic 永久，Pro／Research 赠予 1～12 个自然月，从操作生效时间直接覆盖。预览提示可能缩短已有权益。disable/restore 保留原有效期；恢复不会延长已过期订阅。
- 下单与履约均核验 Policy 和切换保护；新订单保存原权益快照，付款期间 Admin 改动或其他权益变化会使订单保留 paid/pending 及 `ENTITLEMENT_CHANGED`，不静默覆盖。停用不能通过购买／初始化解除。

Admin 和 Billing 共用 `agent_entitlements/assignment.py`，无需模拟管理员或请求 Admin API。
日额度计数保留原 used/held；继续使用原有跨 Revision `daily_balance`，购买、续费和升级不能刷新当天额度。
owner（新任务）、permit、start 实时判断有效期，Permit/Start 截止时间也不超过订阅有效期。
结算/历史锁路径不检查订阅活跃性，已启动调用到期后仍能上报和结算。

`ACTIVE_GRANTS_REQUIRE_DRAIN` 表示旧 Grant 尚未安全关闭，可能仍在等待用量结算。
用户可等待任务及结算结束，再点击“查询支付 / 重试履约”；不能强制释放预留。
没有自动补偿调度器，其他人工权益冲突需管理员根据已支付订单处理，不提供退款实现。

### Pro → Research 差价升级

V1 支持有效期内的有限期 Pro 升级。`POST /billing/quote` 接收 `{plan_id: "research"}`，Backend 校验原权益、目标发布及切换保护，返回 `amount`（整数分）、`currency`、`quoted_at`、`quote_expires_at`、`quote_token`、目标 Policy Revision 和保留的 `subscription_expires_at`。报价有效期为 5 分钟，且不晚于原权益到期时间。

差价采用 Catalog 月价差乘以剩余自然月价值：以原到期时刻为锚点，按上海时区向前划分自然月，完整月份计 1，当前未满月份按剩余微秒 / 该月段总微秒折算。月底按既有 `add_calendar_months` 截断，多月赠予／续费按全部剩余月份计算。使用有理数计算后一次四舍五入至整数分，正剩余期限最低 1 分；例如剩余半个月段差价 1500 分。原权益没有起始日字段，因此月段统一按保留的到期日反推，不从支付金额或来源推断赠予价值。

升级创建订单必须传 `expected_quote: {quoted_at, quote_token}`。Backend 在锁内以该时间重新计算全部金额及条件，校验时间范围和绑定用户、原权益、目标 Revision 的摘要，不接受前端价格。订单 JSON 快照保留报价、原权益、原到期时间与目标 Policy；同一个未过期待支付订单继续复用，不重写金额／渠道。目标发布或原权益变化后必须重新报价。

**普通购买、同套餐续费不请求或依赖报价，也不读取历史报价有效期。** 这两类请求不传 `expected_quote`；显式携带升级报价而当前已不符合升级条件时返回 `UPGRADE_NOT_AVAILABLE`，避免用户确认的差价升级静默变成全价购买／续费。过期后可再次调用 quote；创建新订单时将已过期的待支付升级订单本地标记 closed 并保留原记录，再创建新升级或购买／续费订单。已支付待履约订单始终保留并阻止重复下单。此本地关闭不等于渠道撤销或退款；晚到的验签支付通知仍能确认 closed 订单的付款，之后重新核验权益快照，绝不覆盖已经变化的权益。

支付入口只对未过期报价开放。报价 TTL 限制报价确认／获取支付入口，不作为延迟回调和履约重试的拒绝条件。支付成功后立即尝试分配订单固定的 Research Policy、保持原到期时间；当日 Token used/held 通过既有跨 Revision daily_balance 保留。原期限届满、权益变更、管理员停用、旧 Grant 未排空或 Policy 无效时，保留 paid/pending 及原因；排空后可通过 refresh 安全重试。永久高级权益仍须管理员先明确设置期限。

历史升级订单仅在快照完整且通过原权益／期限校验时恢复支付与履约；缺少必要快照的保留记录和付款事实，返回 `QUOTE_SNAPSHOT_INVALID` 并交由管理员处理，不猜测原权益或金额、不自动退款。

## 用户及回调 API

### 设置页交互

`/settings?tab=subscription` 按当前权益、套餐对比、用量概览、近期订单组织。
选择套餐打开居中原生模态弹窗，背景遮罩、滚动锁定、Tab 焦点循环、Escape／取消／遮罩关闭及关闭后焦点恢复均在弹窗内管理，页面不插入确认区。
弹窗核对价格、周期及每日额度，新订单默认支付宝，可选择微信。
支付宝 precreate 和微信 Native 均显示二维码；每 5 秒通过已有订单 GET 接口读取本地付款及履约状态，不向第三方查单；渠道补查及履约重试保留在订单列表的 refresh 操作。
待支付订单按原订单 ID 恢复支付入口，锁定原金额及渠道；历史支付宝 redirect 入口继续保留。
请求中禁用重复确认与关闭；获取入口失败保留弹窗并刷新订单恢复列表。
Mock 订单不跳外部支付，订单状态变化与支付入口缺失时提供查看订单入口，不将前端跳转视为支付成功。
已完成／已关闭订单默认折叠，未完成订单保留支付入口及查询／重试操作。
测试价格依据套餐 `test_price` 标记显示；Basic 免费且无需支付，支付关闭、未发布、停用、Research 降级、永久高级权益及待安全回落状态禁用，并展示原因。管理员来源不限制购买。
同套餐待支付订单仍按 Backend 规则复用原订单及支付渠道，弹窗明确提示该行为。

`/settings?tab=usage` 与订阅页用量概览共用 `UsagePanel`，通过同源 BFF 读取
`GET /api/v2/agent/entitlements` 的 v2 原始响应，查询缓存按用户隔离并携带预期用户 Header。
展示实际自然日 Token 窗口中的总额度、已用、预留、剩余及按窗口时区格式化的重置时间。
读取失败显示不可用与重试入口，不以零用量替代失败；没有历史趋势数据时不生成趋势图。

用户接口均通过已有同源 BFF，要求登录，只能访问自己的订单。

| 方法 | Backend 路径 | 用途 |
|---|---|---|
| GET | `/api/v1/billing/plans` | 可购套餐、发布状态、支付模式 |
| GET | `/api/v1/billing/subscription` | 当前实际权益、来源、有效期及生效状态 |
| POST | `/api/v1/billing/quote` | 仅 Pro → Research 升级报价 |
| POST | `/api/v1/billing/orders` | `{plan_id, channel, expected_quote?}`；仅升级要求报价，金额等额外字段拒绝 |
| GET | `/api/v1/billing/orders` | 本人近期 20 个订单，刷新页面可恢复支付入口 |
| GET | `/api/v1/billing/orders/{id}` | 已持久化的订单状态，不主动查询支付渠道 |
| POST | `/api/v1/billing/orders/{id}/payment` | 获取/重试同一个未支付订单的支付入口 |
| POST | `/api/v1/billing/orders/{id}/refresh` | 查询渠道；已支付订单安全重试履约 |
| POST | `/api/v1/billing/orders/{id}/mock-pay` | 仅显式启用 Mock 的开发/测试环境可用 |
| POST | `/api/v1/payment-webhooks/{alipay,wechat}` | SDK 验证支付通知；无需用户登录 |

真实商户通知地址配置为公共 Web 的 `/api/payment-notifications/alipay` 或 `/wechat`。
专用 Next 路由按原字节转发请求体，仅透传 Content-Type 和微信签名 Header，不转发用户 Cookie、
Authorization、用户身份或 BFF Secret。不扩大 `clients/backend/forward.ts` 的普通 Header 白名单。
也可以由反向代理把两个固定 Backend 通知路径直接映射到 Backend，须保留原始请求体及微信签名 Header。
禁止因此开放其他 Backend 路由或 Admin 管理入口。
支付宝确认成功响应 `success`；微信成功响应 204；已确认但待履约也确认接收。
前端跳转/返回页不代表支付成功，只展示 Backend 状态。

Payment 内部接口使用独立 `Authorization: Bearer <PAYMENT_SERVICE_TOKEN>`，双渠道统一契约：

```text
GET  /health
POST /internal/{alipay,wechat}/orders
GET  /internal/{alipay,wechat}/orders/{id}
POST /internal/{alipay,wechat}/verify-notification
```

创建请求包含 `order_id`（32 位小写 hex）、`amount`（整数分）、`currency=CNY`、`description`、
本地订单快照的 `app_id`；微信还传 `merchant_id` 并严格核对商户身份。支付宝仅核对 App，不配置或显式传 seller_id，由支付宝依据应用签约关系确定收款方。
响应为 `{kind: "qr", code_url}`；Backend 保存入口时附加 `expires_at`，不增加数据库列。
事实为 `{order_id, transaction_id, amount, currency, merchant_id, app_id, status}`；未查到返回 JSON null。
状态仅为 paid/pending/closed；未知、退款、支付异常不会解释为成功。
Java 不连接业务数据库；Backend 原有金额／App／渠道／模式匹配及微信商户匹配、订单行锁、付款持久化与权益幂等不变。
通知请求体保持原字节和签名 Header；Java 错误只输出稳定代码，不输出 SDK 异常、请求或密钥。

## 本地、Docker 与商户配置

Java 21 + Maven 3.9，在 `apps/payment` 执行 `mvn verify`、`mvn package`，注入本地环境后运行
`java -jar target/payment.jar`；健康检查 `java -jar target/payment.jar healthcheck`。
Backend 仍通过 `PAYMENT_SERVICE_URL` 和独立 token 调用；两端 App、商户身份须与订单快照一致。
原生应用环境和 Docker 环境分别管理，服务不会自行加载 `.env`。
`BILLING_CHECKOUT_ENABLED=false` 暂停业务下单和支付入口获取，不关闭查单、通知确认或权益履约。
回退排空期间保留 `BILLING_PAYMENT_MODE=live`；不能用 disabled 代替暂停，否则会拒绝在途通知。

Docker 仍为 `payment` 服务、内部 8090、`apps/payment/Dockerfile`，不发布宿主端口。
`python infra/docker/prepare-env.py --from-local` 配对两渠道身份及服务 token；默认不启用真实渠道，
不自动迁移商户密钥、不修改原生应用环境。旧 Backend SDK 配置从新生成的 Backend env 中移除；
升级前自行保留受控配置备份，授权人员手工将商户配置和密钥迁入 Payment 环境与挂载目录。
镜像仅包含 jar；`infra/docker/secrets/payment` 只读挂载到 `/run/secrets/payment`，UID/GID 65532 必须有最小读取权限。

| 服务 | 脱敏配置项 | 要求 |
|---|---|---|
| Backend + Payment | PAYMENT_SERVICE_TOKEN | 独立内部凭据，两端一致 |
| Backend | PAYMENT_SERVICE_URL | Docker 为 http://payment:8090；本地填写可达内部地址 |
| Backend | BILLING_CHECKOUT_ENABLED | 默认 true；false 暂停下单／获取入口，保留入账及履约 |
| Backend + Payment | ALIPAY_APP_ID | 与本地订单快照的 App 一致；无预期 seller 配置 |
| Payment | ALIPAY_ENABLED、ALIPAY_SANDBOX | 默认 false／true，正式环境须明确选择 |
| Payment | ALIPAY_PRIVATE_KEY_FILE、ALIPAY_PUBLIC_KEY_FILE | 应用 PKCS#8 RSA 私钥、支付宝验签公钥；PEM 或裸 base64 |
| Payment | ALIPAY_NOTIFY_URL | 专用 HTTPS /api/payment-notifications/alipay |
| Backend + Payment | WECHAT_APP_ID、WECHAT_MCH_ID | 与本地订单快照一致 |
| Payment | WECHAT_ENABLED | 默认 false |
| Payment | WECHAT_CERT_SERIAL、WECHAT_PRIVATE_KEY_FILE | 商户 API 证书序列号与 PKCS#8 PEM 私钥 |
| Payment | WECHAT_API_V3_KEY | 32 字节密钥，用于 AES-GCM 解密 |
| Payment | WECHAT_PUBLIC_KEY_ID、WECHAT_PUBLIC_KEY_FILE | 可选平台支付公钥模式，必须成对配置 |
| Payment | WECHAT_NOTIFY_URL | 专用 HTTPS /api/payment-notifications/wechat |

微信未配置平台公钥 ID 时使用官方 SDK 自动平台证书模式；启用时初始化会向官方接口下载证书，
因此只有获授权的运行环境才能启用。离线测试使用临时平台公钥模式，不进行证书下载。
支付宝通过 SDK RSA2 验签通知，严格拒绝重复字段；微信先校验签名与 5 分钟时间窗口，再由 SDK 解密。
支付宝国内交易的通知缺少 trans_currency 时按 CNY 契约处理；显式非 CNY 拒绝。
锁定 Java SDK TradeQuery 响应缺少可独立核验的 app_id；此限制与 seller_id 无关。成功查单返回
`PAYMENT_QUERY_IDENTITY_UNVERIFIED` (409)，不得根据本地配置合成 App 身份补单；依赖可信通知入账。

Mock 继续要求 `ENVIRONMENT=development/test`、`BILLING_PAYMENT_MODE=mock`、`BILLING_MOCK_ENABLED=true`；
不依赖商户配置。生产环境拒绝 Mock。live 包含官方沙箱模式；沙箱不等同正式收款。

## 支付宝支付事实与收款方记录

支付宝使用固定应用的直接收款接入，precreate 不显式指定 seller_id，由支付宝根据现有 App 及签约关系确定收款方。无预期 seller 配置、比对、临时限额或待人工核对模式。

通知必须通过 RSA2 验签、App ID、订单编号、金额、CNY 币种、交易状态检查，Backend 继续核对渠道及订单模式、约束交易号唯一并幂等履约。实际通知 seller_id 作为 PaymentFact.merchant_id 传递并保存至订单 merchant_id，仅记录渠道事实，不与预期账号比较；不会从本地配置伪造此字段。Mock 的既有身份约束不变。

微信继续严格校验 App ID 和 mchid，Backend 仍与订单固定商户号比对，不受支付宝简化影响。

本地手动支付测试使用明确的小额 SKU；临时 HTTPS 网关只允许两条通知 POST 精确路径，不对外暴露 Web 或 Admin。隧道地址变化时须更新本地通知 URL，已有交易仍须保留可用通知接收及处理能力。

## 历史订单与回退

不执行数据迁移或删除订单，不改金额、模式、身份、权益。两渠道统一以持久化业务订单的原始 32 位小写 UUID hex 作为 out_trade_no；创建、重试、查询和通知使用同一编号，无编号转换或版本标记。
业务订单事务提交后才首次请求渠道；响应丢失不代表外部未创建，重试仍使用原编号和原金额、商户身份。
本次迁移未产生真实或沙箱 sz_ 外部交易，已确认不需要兼容未投入使用的编号实现；旧实现的原 UUID 通知及 redirect 入口继续兼容。
参考 Abyter 的日期加数字编号未提供实际冲突证据；商户/App 及通知入口仍须按深知独立配置，UUID 随机唯一性不替代这些隔离要求。

### 支付入口恢复

- 支付宝二维码有效期设置为 10 分钟；微信 Native code_url 有效期为 2 小时。Backend 从请求开始计时，保守保存 expires_at。二维码失效不等于第三方交易关闭，更不等于业务订单关闭。
- 未过期入口直接返回；过期或旧 QR 缺少有效期时，用户通过原 payment 接口重新获取。历史 redirect 和 Mock 行为保留。
- 恢复在订单行锁内串行执行有超时上限的渠道请求，避免并发请求互相覆盖或使微信前一次二维码失效；暂停开关继续禁止恢复新入口。
- 一律使用同一 UUID、原金额和商户/App 重新预下单，不清空入口、不更改编号。失败保留原入口和订单，不推断支付成功或关闭；渠道业务拒绝返回 PAYMENT_ENTRY_UNAVAILABLE，提示核查，通知仍正常入账。
- 微信官方明确支持原单号、原参数重入下单刷新二维码；超过交易付款期限不是二维码刷新问题，不能据此自行换号。
- 支付宝公开资料未给出可覆盖全部交易状态的同号过期恢复保证。本实现只尝试原号预下单；是否返回有效新码、已扫码/已付款/交易过期后的错误需在授权商户环境确认。拒绝恢复时不自动创建另一笔交易，本轮不增加完整关单/重开生命周期。
- 本地状态轮询只读数据库，直到 closed 或履约 completed 才停止；不因支付宝主动查单身份限制而停止。

渠道规则：[微信 Native 下单](https://pay.wechatpay.cn/doc/v3/merchant/4012791877)、[微信接入易错点（二维码重入）](https://pay.wechatpay.cn/doc/v3/merchant/4054257695)、[支付宝预创建参数](https://open.alitrip.com/docs/doc.htm?articleId=862&docType=4&treeId=180)。同号恢复、超时重试及晚到通知仍须真实联调验证，离线替身测试不证明官方网关行为。

切换须协调 Backend、Payment 及环境配置，同时保留旧镜像和受控 env 备份。
回退前设置 BILLING_CHECKOUT_ENABLED=false，重建 Backend 生效；保持 live 模式、商户配置、公共通知入口和当前双渠道 Java 适配，确认在途交易及履约排空后再协调回退。
原 UUID 避免了编号导致的回退障碍，但旧 Backend 的支付宝入口恢复是 page.pay，不能假定可直接接管本轮 precreate 在途交易。暂停不撤销已发二维码，本地 closed 不等于渠道关单；未排空时不能直接回退渠道实现。
无需回滚数据库或用户权益；任何已确认付款与履约记录均保留。

## 安全测试与真实支付前置条件

Backend：`uv run --locked python -m unittest tests.test_payment_providers tests.test_billing_postgres tests.test_billing_membership`。
数据库用例要求显式本机 `*_test` 数据库，每例创建并清理随机 schema，包含当前套餐管理迁移。
Java：`mvn verify`；Web：`pnpm typecheck`、`pnpm test`；环境工具：
`python -m unittest discover -s infra/docker/tests -p test_prepare_env.py`。

跨服务测试可在 Backend uv 环境运行 `uv run --locked python ../payment/prepare-test-env.py` 生成忽略目录中的临时密钥，
将 `.cache/payment-java-tests` 只读挂载为 `/test-keys`，使用其中测试 env 启动独立 Java 服务。
仅将测试服务端口绑定 loopback。Backend 测试设置 `PAYMENT_TEST_URL`、`PAYMENT_TEST_PRIVATE_KEY_FILE` 及
`BILLING_TEST_DATABASE_URL`。交易创建使用测试替身，通知走真实 Java SDK 验签；绝不调用真实渠道交易接口。
普通命令未提供这些测试参数时会跳过数据库／跨服务用例，不能据此判定完整验收通过。集成验收须同时设置三项参数并确认 skipped=0，检查实际执行数量；冷启动证书策略测试在独立 JVM 中执行。

真实联调前必须由商户负责人确认复用授权、商户/App 绑定、产品权限（支付宝当面付／微信 Native）、
私钥及平台公钥／证书有效性、回调地址隔离和公网 HTTPS 可达性，并批准测试金额与操作人。
新配置不得覆盖专知原有配置；真实密钥仅注入批准的运行环境，不能写入 Git、镜像或报告。
依次验证真实下单、钱包支付、渠道响应验签、通知、金额／身份核对、重复通知与权益发放。
没有商户授权时不得执行真实交易；本地离线与测试库通过不代表真实支付验收。

官方 SDK：[支付宝 Java](https://github.com/alipay/alipay-sdk-java-all)、
[微信支付 Java](https://github.com/wechatpay-apiv3/wechatpay-java)。
