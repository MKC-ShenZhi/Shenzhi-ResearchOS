# 深知、专知 backadmin 与 Abyter 四仓库支付研究及商业上线准备分析

分析日期：2026-12-10（Asia/Shanghai）
性质：只读源码研究与方案建议；保留四仓库分析，新增深知本地套餐管理合并分支对照；仅更新本报告，不开发功能、不变更配置、不执行付款。

**最新阅读口径：** 第 7–8 节保留深知 `dev` 基线；第 14 节是本次 `feat/plan-management-redesign@5ff10250` 的补充分析和对旧结论的修正。涉及最新定价、商品后台、订单、Policy 自动追平及支付接入约束时，以第 14 节为准。第 9 节方案矩阵仅作历史候选比较，本轮不确定最终 Abyter 接入方案。

## 1. 先读结论

1. **本次提供的专知仓库并不是完整支付项目，而是 `zhuanzhi-admin` Java 管理后台。** 能证实 VIP 内容管理、会员到期查询和 VIP 时间邀请码管理，不能证实支付宝或微信接入、订单、异步通知、支付后发放权益。它依赖仓库外的 `release-zhuanzhi-tool` 等组件。不能据此画出一条“专知已经实现且可迁移”的支付链路。[Z1–Z6]
2. **深知已具备较完整的支付业务骨架，且有支付宝沙箱闭环通过的历史工程记录。** 订单、渠道适配、验签、独立履约、会员期限、续费、差价升级和 Agent 授权均有实际代码。2026-11-26 记录描述人工沙箱付款后通知入账及权益到账；它是历史验收记录，不是本轮复验，也不能证明当前版本或生产商户已验收。[S1–S13、S20]
3. **深知尚不能据此宣布商业支付可上线。** 正式主体与产品权限、正式价格、稳定通知入口、漏通知补单、退款及付费未到账处置、运营对账、监控和恢复验收仍需要闭环。特别是当前支付宝查询成功也拒绝生成支付事实，通知丢失时用户刷新不能完成补单。[S1:249–323、S4:76–90、S13:154–190、S21]
4. **新增 Abyter 资料证实了专知相关支付实现及会员业务关联，但没有证实其是成熟的通用支付服务。** Abyter 包含微信 API v3 风格 Native／H5／JSAPI 与支付宝 `alipay.trade.precreate` 扫码支付，付款后调用共享 `VipService` 兑换会员时间；前端同时有公开收银页和管理页。它直接依赖专知身份、VIP 和内容数据，未见可供任意业务方安全调用的应用级认证、独立业务订单映射和结果通知协议。[A1–A12、F1–F4]
5. **现有 Abyter 不能原样作为深知收款依据。** 已定位支付宝回调缺少验签及金额／商户核对、微信回调只解密未见通知签名验证、并发与履约恢复缺口，以及匿名用户跳转签发 Token 的认证风险。它们是代码风险，不表示本轮已证实线上被利用。[A3–A7、A11]
6. **本次新增套餐管理分支已改变商品权威来源和运营能力。** `feat/plan-management-redesign@5ff10250fcf011a59efe0a9a595dffc60c57f1b0` 使用 DB Profile＋SKU、多周期定价、可视化 Policy 发布、统一权益读口和同档惰性追平；原 dev 的“固定代码价格、无商品后台／支付订单运营查询”不再适用于该分支。支付渠道 Provider、验签及付款／履约分离仍保留。[N1–N14]
7. **保留深知用户、套餐、订单、订阅及权益，仅研究渠道能力／获准商户资源复用，与新分支没有架构冲突。** 但必须让新建订单价格由深知确定、历史金额与期限按订单快照、权益按订单固定 Policy 并经过现有冲突检查；自动追平和 Feature 即时配置带来的边界见第 14 节。本轮不确定是否调用 Abyter，也不确定最终接入形态。

## 2. 范围、版本与证据口径

| 项目 | 分析基准 | Commit SHA | 提交日期 | 本轮边界 |
|---|---|---|---|---|
| Shenzhi-ResearchOS（历史比较基线） | 本地 `dev` | `ef43d9ea90fe81d5ad8835668905cdcdb0e0db0f` | 2026-12-09 | 用 `git show dev:<path>` 读取版本内容；未 fetch，不代表远端最新 |
| Shenzhi-ResearchOS（本次新增对象） | 本地 `feat/plan-management-redesign` | `5ff10250fcf011a59efe0a9a595dffc60c57f1b0` | 2026-12-10 | 本地合并版本；仅静态对照，不启动或运行迁移 |
| zhuanzhi-reference（用户所称 backadmin，本仓库 artifact 为 zhuanzhi-admin） | 当前 `master` 的 HEAD | `e734d34629507c13d358b7cd92e0737affd56378` | 2021-12-24 | 只读 Git 树和源码；未启动、编译、下载依赖或访问数据库 |
| abyter-reference | 当前 `main` 的 HEAD | `b39925acb4ca680e0e37fadcbbdc541e1d62a2d9` | 2023-10-31 | Java 支付及内容业务后端，236 个已跟踪文件 |
| abyter-admin-reference | 当前 `main` 的 HEAD | `cbf6531d1587740fd02942c0a7fcda147fc7aae3` | 2023-10-24 | Vue 3／Vite 前端，247 个已跟踪文件 |

首次四仓库分析时深知工作树为 `dev`，当时相关已跟踪内容与 dev 一致；本次开始时工作树为 `feat/plan-management-redesign`，HEAD 为上述合并提交，已跟踪内容干净。原报告及知识导航相关未跟踪记录均保留，本轮只更新报告。专知开始时工作树干净。两个新增参考仓库开始时工作树均干净，Git 版本树未包含 AGENTS.md。参考仓库均未更改。报告中的行号对应各自标注提交。**S 索引仍指 dev，N 索引指本次 feat；本地链接打开当前工作树，不能据其当前行号覆盖 dev 证据。** 可用 `git show ef43d9ea90fe81d5ad8835668905cdcdb0e0db0f:<文件路径>` 或 `git show 5ff10250fcf011a59efe0a9a595dffc60c57f1b0:<文件路径>` 查看相应版本。

**证据分类：**

- **代码事实**：提交中的实现、接口、依赖声明及配置模板。证明“存在实现”，不证明生产已启用。
- **记录事实**：仓库文档记载的既往操作和结果；本轮未连接环境独立复验。
- **合理推断／建议**：从实现推导的失效场景、改进方向与验收标准。
- **待确认**：仓库不能提供答案的商户资质、线上状态、合同权限、外部组件行为。

本轮未读取实际 `.env`、商户私钥、证书私钥、Token、密码、交易数据或日志；专知 `application.properties` 与部署上传脚本未打开。仅查看配置模板及必要源码。未扫描 Git 历史中的凭据，未访问生产。外部查询仅使用通用技术词核对官方接入说明，未上传源码或商户信息。未打开其他本机 Maven 缓存、JAR 或未获提供的仓库。专知配置内容未读，因此不能宣称它“没有配置”或“已经泄露密钥”。新增 Abyter 分析同样不打开任何 application*.yml、前端 .env.*、JWT 凭据常量或 PEM 文件；相关源码通过临时过滤器省略长字面量、注释中的样例载荷、敏感配置赋值和实际地址后阅读。Git 文件名显示有私钥命名资源，这只证明文件被跟踪，不证明其内容、真实性或当前有效性。临时过滤器不作为交付物保留。

## 3. 支付入门：三个不同的事实

“用户回到成功页面”“支付平台确认收到钱”“深知已开通权益”是三件事。浏览器页面可关闭、可伪造，平台通知会延迟或重复，权益发放也可能因旧任务未结束而暂时失败。可靠链路应为：**创建本地订单 → 发起平台支付 → 获得可信平台支付事实 → 记录付款 → 发放权益 → 验证实际授权**。

深知把 `payment_status` 与 `fulfillment_status` 分开：

| 业务状态 | 含义 | 当前处置 |
|---|---|---|
| pending / pending | 尚未确认付款 | 获取支付入口，等待通知或查询 |
| paid / pending | 已确认收款，权益未到账 | 保留付款；重试履约或人工处理 |
| paid / completed | 付款及权益均完成 | 重复回调不再延长期限 |
| closed / pending | 本地或平台关闭 | 不等于退款；仍可能收到延迟的真实付款通知 |

这些状态直接来自订单模型及服务实现。[S1:160–323、S2] “订阅”在本项目表示有到期日的使用权益，当前是用户每次主动付款，**没有自动续扣协议或定期扣款实现**。[S12:118、S3]

## 4. 专知：实际能还原到哪里

### 4.1 仓库身份与依赖边界

Git HEAD 共 67 个已跟踪文件，以 `src/main/java/ai/zhuanzhi/admin/` 为主；无支付、订单或订阅命名文件。对已跟踪 Java 文件检索 `alipay / wxpay / wechatpay / unifiedorder / out_trade_no / trade_status / notify_url / refund / 支付 / 订单`，未发现命中。此为本次版本的检索结果，不能排除支付逻辑藏在外部依赖中。

`pom.xml` 声明项目为 `com.zhuanzhi:zhuanzhi-admin:0.1`，Java 1.8，Spring Boot Web `1.5.3.RELEASE`；共享版本 `0.2` 用于 `zhuanzhi-crawlercore`、`release-zhuanzhi-tool`。当前 POM 没有直接声明支付宝或微信支付 SDK；传递依赖未下载核验。[Z1]

入口只扫描 `ai.zhuanzhi.admin`，排除 Spring 的 JDBC/Mongo 自动配置；VIP Controller 直接使用共享库中的 Mongo DAO。数据库初始化和连接细节不在已审阅入口中，不能推定使用了 Spring 数据事务。[Z2、Z3–Z6]

```mermaid
flowchart LR
  A[管理端调用方：本仓库未提供界面] --> B[Spring Boot Admin Controller]
  B --> C[LoginFilter]
  B --> D[VIP 内容与资源管理]
  B --> E[VIP 时间邀请码管理]
  B --> F[用户 VIP 到期查询]
  D --> G[仓库外 tool 库：DAO / Model / CDN]
  E --> H[仓库外 VipService]
  F --> G
  G -.实现与配置未提供.-> I[(MongoDB / 文件存储)]
  H -.兑换与权益更新未提供.-> I
  P[用户购买 / 第三方支付 / 回调] -.当前仓库无法定位.-> Q[待原维护人员提供源码与部署拓扑]
```

### 4.2 可确认的 VIP 业务

| 能力 | 实际实现 | 能证明什么／不能证明什么 |
|---|---|---|
| VIP 资源管理 | `VipResourceController` 上传图片/PDF，调用 `ImageCache.uploadVipFile`，保存 `VipResource` | 有运营素材管理；无法证明下载鉴权、付费后访问保护或存储签名链接策略。[Z5:37–87] |
| VIP 内容管理 | `VipDocController` 保存 `isFree/isLink/resourceIds/downloadLinks`，维护 online/offline | 有免费／付费标识和内容上下架；不是支付订单和会员授予。[Z4:111–212] |
| 时间邀请码 | POST `invite-codes/vip-time` 接收 `vipDays`，委托 `VipService.insertVipTimeInviteCode` | 能创建“按天”的 VIP 邀请码；不能看到用户兑换入口、延长方式及并发幂等。[Z3:99–105] |
| 使用记录 | 按 `remainCount` 和 `consumeLogs.userId` 查询；已消费邀请码拒绝删除，再调用 `deleteUnconsumedInviteCode` | 有保留消费痕迹的意图；原子性和服务端复核需共享库确认。[Z3:66–80、107–124] |
| 会员到期查询 | `vipExpiryDate > System.currentTimeMillis()` | 能确认使用到期时间识别 VIP；无套餐、支付订单或发放来源证明。[Z6:66–70] |

一个具体逻辑问题是 `isVip != null` 时始终添加“大于当前时间”条件，传 `false` 也会查有效 VIP，而不是非 VIP。这是实际可定位的管理查询缺陷，不应照搬。[Z6:38、66–70]

### 4.3 支付渠道、接口版本及完整购买链路

| 待还原环节 | 当前仓库结论 |
|---|---|
| 第三方渠道、直营商户或服务商模式 | 未找到证据，不能断言使用微信／支付宝或聚合支付 |
| 微信 API v2/v3、支付宝接口名称、SDK 版本 | 未找到证据；Spring 版本不等于支付接口版本 |
| 商户号、应用绑定、签约产品、结算主体 | 未核实，不读取真实配置来猜测 |
| 前端购买、定价、下单、订单存储 | 本仓库未定位 |
| 平台支付通知、验签、金额核对、应答 | 本仓库未定位 |
| 支付后发 VIP、重复通知幂等、退款／关单／对账 | 本仓库未定位 |
| VIP 邀请码兑换和具体发放算法 | 只看到创建调用；核心实现依赖仓库外 `VipService` |

因此不能交付一条有源码支撑的“专知购买→支付→回调→会员到账”时序。能够交付的是**已定位的管理端子链路及明确缺失清单**。合理推断专知另有共享工具项目、用户 API／网站及运行配置；无法确认支付一定在哪个仓库。新增 Abyter 已定位相关支付代码及对同一 VipService 的调用，见第 5–6 节；但共享库实现和实际线上部署仍未提供。此前“当前仓库无法还原”仅针对 backadmin，不再作为全部参考资料的结论。应向维护人员补充共享库源码和脱敏拓扑，而不是直接索取商户私钥。

### 4.4 值得参考与应避免迁移的内容

可参考的业务经验是：把内容上下架和免费属性作为运营配置；用到期日表达时间权益；保留兑换消费记录；对已使用凭证限制删除。这些是业务思路，尚不能作为支付安全或账务可靠性的范例。[Z3–Z6]

明确不应照搬：

- **认证缺口：** `LoginFilter` 找不到管理员时，若 `Referer` 缺失或以 `swagger-ui.html` 结尾便放行；该 Filter 注册到 `/*`。按代码可形成管理认证绕过路径。是否被外部网关拦截未知，不应把历史部署安全性与代码漏洞混为一谈。[Z7:64–87、Z2:48–53]
- **CORS 与日志：** 从请求 Referer 构造允许来源并允许 credentials；认证前遍历打印所有请求参数。这可能暴露提交内容，且不是可信来源白名单。此处只分析代码，没有读取真实日志。[Z7:27–34、46–56]
- **过旧技术栈：** Java 8 和 2021 年版本仓库中的 Spring Boot 1.5.3 是现有事实；不建议把旧框架和依赖图引入深知。本轮未做完整 CVE 审计，不列未经核验的漏洞编号。[Z1]
- **校验与异常语义有限：** 创建邀请码的 Controller 对 `vipDays` 未见范围校验，是否由外部服务兜底未知；`ExceptionController` 的 `@ControllerAdvice` 被注释，不能把该类当作已启用的统一异常处理。[Z3:99–105、Z8:11–20]

## 5. Abyter 后端与前端：实际支付架构和业务闭环

### 5.1 系统身份：可独立运行的业务应用，尚非通用支付平台

**代码事实：** Abyter 有自己的 Spring Boot `Application`、MyBatis Mapper、支付接口、订单表和管理界面；后端声明 Java 8、Spring Boot `2.0.4.RELEASE`、MySQL JDBC、MongoDB、微信 `wechatpay-apache-httpclient:0.4.3` 和支付宝 `alipay-sdk-java:4.22.57.ALL`。同时依赖 `release-zhuanzhi-tool:0.2`、`zhuanzhi-api:0.2`，入口扫描专知工具和用户服务包。[A1、A2]

前端虽叫 `abyter-admin-reference`，实际同时包含公开支付页、用户订单、内容购物车、会员商品管理和运营管理，不是只有管理员界面。它使用 Vue 3、Vuex、Vue Router、Element Plus、Axios、Vite 与微信 JS SDK；API 地址从 `VITE_APP_BASE_API` 读取，Router 基路径为 `/vpay`。[F1、F2、F4、F5]

**判断：** 可以把 Abyter 看作一个可单独部署、为专知会员及内容销售提供收银页面的业务系统；不能把“有 HTTP API”和“能独立启动”推导为“已具备向其他业务提供安全支付服务的契约”。核心耦合见第 6 节，接入方案见第 9 节。

```mermaid
flowchart TB
  USER[用户浏览器] --> FE[Vue 前端：公开收银页 / 内容商城 / 管理页]
  FE --> API[Abyter Spring Boot API]
  API --> VIP[会员 OrderApi + PaymentOrderService]
  API --> CONTENT[MilitaryOrder：内容商品订单]
  API --> PAY[PaymentUtil：渠道适配]
  PAY --> WX[微信 v3 风格 Native / H5 / JSAPI]
  PAY --> ALI[支付宝 precreate 扫码]
  WX --> NOTIFY[Abyter /vpay 固定通知接口]
  ALI --> NOTIFY
  NOTIFY --> VIP
  NOTIFY --> CONTENT
  VIP --> SQL[(MySQL payment_order / vip_type)]
  CONTENT --> SQL2[(MySQL 内容订单 / 用户商品关联)]
  VIP --> LIB[仓库外 VipService：创建和兑换时间邀请码]
  LIB -.内部实现未提供.-> MONGO[(专知会员与身份数据)]
  API --> MONGO
  API --> ZDOC[(专知内容 MongoDB)]
```

图中代表代码调用边界，数据库的实际实例、连接账户及是否和旧站共用，因未读运行配置而不能确认。[A2、A5、A9、A12、A14]

### 5.2 真正调用的支付渠道与接口版本

| 渠道／场景 | 实际调用 | 实现完成度边界 |
|---|---|---|
| 微信 PC 扫码 | `wechatPay()` → JSON 下单 → `code_url` → Base64 二维码 | 有 Native 接入代码；请求使用 appid/mchid、CNY 分、商户私钥签名及平台证书响应验签。[A4:104–113、181–262] |
| 微信手机浏览器 | `wechatH5NativePay()`，补 `payer_client_ip` 和 `h5_info.type=Wap`，返回 `h5_url` | 前端按设备选择 H5 并跳转；需要另行确认 H5 产品和网站场景权限。[A4:126–132、194–205、F2:292–302] |
| 微信内浏览器 | OAuth 取得 openid；JSAPI 下单取得 prepay_id；SHA256withRSA 生成调起参数；前端 `wx.chooseWXPay` | 存在接入链路，但后端返回 signType 为 HMACSHA256，前端显式改用 RSA。不能把旧工具常量当成协议事实。[A4:72–101、142–167、412–416、F2:269–289] |
| 支付宝扫码 | `AlipayTradePrecreateRequest`／`alipay.trade.precreate`，RSA2，`qr_code` 转 Base64，二维码有效期设为 10m | **不是深知的电脑网站 `alipay.trade.page.pay`。** H5Order 的支付宝分支仍调用同一预创建二维码逻辑，不等于接入支付宝 WAP 支付。[A3:104–123、A4:348–374] |
| 内容单独购买 | `wechatMilitaryPay()`／`militaryAlipay()` | 复用渠道实现，使用另一组配置通知 URL 和独立订单表。[A4:115–123、265–326、378–404、A9] |

微信以官方 API v3 HttpClient 库、JSON、mchid、平台证书及 AES-GCM 通知密文为依据，判断主支付链路为 v3 风格。实际网关 URL 从未打开的运行配置读取，不能确认当前 profile 指向正式、测试或其他地址。`WXPayUtil` 中保留 MD5/HMAC/XML 旧工具，不证明主链路是 v2；其 `isSignatureValid()` 未见被本次通知处理调用。[A1:114–124、A4、A20:139–174]

支付宝 SDK 客户端同样接收配置网关和 AppID。仓库存在正式名称的 profile，也不能证明生产已部署或对应商户已签约。两个 Abyter 版本没有本次发现的脱敏联调验收记录；本轮未运行它们。[A1、A6、A7]

### 5.3 会员购买完整路径

1. 用户进入 Vue `/payment/:id`，页面从路由取 userId。前端支付路径加入匿名白名单。[F2:378–438、F4:12–49]
2. GET `/Order/create` 用传入 userId 查询专知身份／profile，生成 orderNo，返回昵称等信息，并记录浏览器／设备访问；这一步**尚未插入支付订单**。[A3:57–71、A14:41–47]
3. 读取 `/VipType/allVipType` 商品列表，选择 typeId、金额、VIP 天数和渠道。前端把金额 `parseInt` 后随 userId、orderNo、描述、day 一起提交。[F2:258–266、428–438]
4. 后端 `checkType()` 读取数据库商品，对金额和天数做相等校验。因此不能简单断言“Abyter 完全相信前端价格”；但它仍接收客户端身份、订单号及金额，并非深知的后端快照模式。[A3:79–95、A8:72–78]
5. 按设备选择 `/Order/order`、`/Order/H5Order` 或 `/Order/jsOrder`，**先请求渠道，再写 MySQL payment_order**。会员请求金额是整数元，微信乘 100 为分，支付宝按整数格式传 total_amount。[A3:79–158、A4:190、355、A5:51–68]
6. 用户扫码／调起钱包。PC 以一秒间隔轮询 `/Order/status`；手机按钮“已支付”只是触发状态查询，没有直接发放权益。查询读取本地 MySQL 状态，**不是主动向支付平台查单**。[F2:315–347、A3:184–186、A5:136–145]
7. 微信回调读 `resource` 并调用 AES 解密；支付宝回调直接读取表单。服务查 orderNo，将支付状态、渠道交易号、支付时间等写回 MySQL。[A7:48–69、94–121、A5:72–132]
8. 会员回调随后调用 `userVipCreate()`：创建 VIP 时间邀请码 → 用该邀请码给指定专知 userId 充值时间 → 把邀请码 ID 写到支付订单。实际权益更新由外部 `VipService` 执行，计算到期日的内部算法不在四仓库中。[A5:148–156]
9. 前端看到本地查询成功后提示成功并跳转专知 VIP 内容入口；这说明产品面向专知会员，不证明此刻会员发放成功，因为订单状态和发放结果没有独立状态闭环。[F2:331–347、A5:108–156]

```mermaid
sequenceDiagram
  actor U as 用户
  participant V as Abyter Vue 收银页
  participant A as Abyter API
  participant P as 微信 / 支付宝
  participant M as MySQL
  participant L as 仓库外 VipService
  V->>A: Order/create(userId)，读取商品列表
  A-->>V: orderNo + profile 摘要
  V->>A: Order/order 或 H5Order/jsOrder
  A->>M: 校验商品金额与天数
  A->>P: 渠道预下单
  P-->>A: code_url / h5_url / prepay_id
  A->>M: 写入 NOT_PAY 订单
  A-->>V: 二维码 / 跳转地址 / 调起参数
  U->>P: 人工付款
  P->>A: /vpay 渠道通知
  Note over A: 微信有解密；支付宝未见验签；两者均缺关键业务核对
  A->>M: 更新 SUCCESS 等渠道状态
  A->>L: 创建邀请码，再兑换 VIP 时间
  A->>M: 写邀请码 ID（异常可能无法完成）
  A-->>P: 固定成功应答；发放返回值未被检查
  loop PC 约每秒
    V->>A: Order/status(orderNo)
    A->>M: 查询本地状态
    A-->>V: 不是 NOT_PAY 就返回成功
  end
```

该图忠实呈现当前实现及缺陷，不是推荐的支付设计。

### 5.4 内容／“课程平台”路径及前端真实能力

当前提交的可见实质业务以**专知 VIP 和专题文档／内容商品购买**为主。名称包含 course 的前端页面是空壳，不能据仓库标签推断课程学习、视频交付或学习进度能力完整。[F7]

内容购买接口 `/MilitaryOrder/order` 与会员不同：它从登录上下文取 userId，按提交商品 ID 从数据库计算总价，然后请求渠道，写 `military_payment_order` 和 `user_military_document` 关联。支付通知更新内容订单状态并移除购物车；下载接口根据订单归属获取下载链接。[A9:65–98、147–154、A10:58–89、93–139、172–197]

值得参考的是服务端按商品 ID 算价、区分会员与单件内容商品，以及运营能查询订单。但有一个直接影响“付费交付”可信性的缺口：`getTopicDocumentDownloadLink()` 只校验订单存在和归属，未校验 SUCCESS；商品关联又在付款前创建。按当前方法链，存在本人未支付内容订单也能请求下载链接的风险，不能把该链路当作安全交付范例。本轮未实际发请求验证。[A10:78–87、172–197、A9:147–154]

| 前端名称／页面 | 实际完成情况 |
|---|---|
| 公开会员收银页 | 商品列表、渠道／设备分支、二维码／钱包调起、本地状态轮询，均有代码。[F2] |
| 内容商城与个人内容订单 | 购物车下单、支付轮询、个人订单和请求下载链接有代码。[F8] |
| 会员商品管理 | 后端存在商品增删改查和公开列表；前端有 vipType 路由及页面。[A8、A16、F1] |
| 订单运营 | 订单号、金额、渠道、状态、支付时间和用户信息查询；前端存在到 backadmin 用户管理页的外部链接。[A17、F6:64–138] |
| 收入统计 | 按本地 SUCCESS 订单按月 sum(pay_money)、count(id) 绘图；**不是平台交易／结算账单对账**。[A13、A18、F9] |
| 退款记录 | 文件存在但模板和逻辑为空，交易路由中的退款／支付记录项处于注释段；没有发现退款渠道调用。[F7、F10] |
| 支付记录独立页／课程管理页 | 支付记录仅示例标题；课程页面空模板，不能计作完整能力。[F7] |

### 5.5 订单持久化、异常与安全：关键发现

下表限定为给定提交的代码分析；未调用任何真实接口，也未证明当前线上系统是否仍运行这些版本。若线上已有修复，需提供对应 SHA 和脱敏验收证据。

| 发现 | 源码事实 | 影响判断与上线要求 |
|---|---|---|
| **支付宝回调缺少认证与业务核对** | `/vpay/alipayNotify` 与内容回调直接读参数、找订单、写状态；未调用 RSA 验签，未比较 total_amount/app_id/seller_id，也未核对订单渠道。[A7:94–145] | 不能把通知视为可信支付事实；存在伪通知驱动订单／权益修改的路径。必须补验签、订单六要素和状态核对后才可依赖其结果。 |
| **非成功支付宝通知也会进入 VIP 发放** | 非 TRADE_SUCCESS 被映射为 NOT_PAY，但 `alipayPaymentOrderUpdate()` 仍返回 userDetails；调用方不检查成功状态便 `userVipCreate()`。[A7:106–119、A5:108–132] | 即使补了签名，仍需显式成功状态门禁；“验签成功”不等于“支付成功”。 |
| **微信只解密，未见通知签名验证** | Controller 接收解析后的 JSONObject，未读取 Wechatpay 签名 Header／原始 body；`decodeWechat()` 只调用 AesUtil；更新订单未比较金额、mchid、appid、币种／event_type。[A7:48–87、A4:335–344、A5:72–103] | AES-GCM 认证解密有其密码学保护，但不替代平台通知签名、重放防护及业务核对；HTTP 出站响应验签不等于入站回调验签。 |
| **支付成功后发放失败可能永久漏发** | 先更新 MySQL SUCCESS，再兑换邀请码；异常转换为 ResultModel 失败，但回调不检查发放返回值。下一次通知见 SUCCESS 就返回 null。[A5:84–103、114–132、148–156、A7:57–69、113–121] | 已付款无独立履约 pending／错误／恢复队列；平台重发也可能不再触发会员补发。应引入付款与履约分离及可追溯恢复，不能仅增加回调次数。 |
| **幂等仅先查后写** | SQL 按 order_no 无条件更新，未带原状态条件或行锁；两个服务方法无可见事务包裹；每次发放创建新的邀请码。[A5、A13:6–29] | 并发回调可能重复发放；共享库若仅按单个邀请码幂等，无法自动兜住新建多个邀请码。原库约束未提供，不能保证没有其他保护。 |
| **下单先外部后本地** | 请求渠道后才调用 createPaymentOrder，且忽略其失败返回值；内容订单亦如此。[A3:86–94、118–121、153–156、A9:89–96] | 网络／数据库故障可能使渠道有单而本地无单，快回调也可能找不到订单；缺少持久化创建意图与恢复。 |
| **金额精度不适配深知** | 请求 Order.orderMoney 是 int 元，前端 parseInt；持久化金额为 DOUBLE；商品校验用 double 相等。[A15:16、A4:190、355、A8:72–75、A19:12、F2:261] | 19.90 元、差价分等不能通过原接口直接无损表达；不是把深知金额除以 100 就能复用。须统一最小货币单位与舍入规则。 |
| **状态查询语义过宽** | 本地不存在／NOT_PAY 才返回失败，其余字符串成功。[A5:136–145、A10:152–160] | CLOSED／PAYERROR 或其他状态可能被页面误报已付；也不能区分 paid 与 fulfilled。 |
| **身份与业务隔离薄弱** | 会员下单、查状态均被登录拦截器排除；userId／orderNo 来自请求；没有通用业务方签名认证。内容接口虽取登录用户，状态查询方法仍未绑定订单归属。[A6:42–58、A3、A9:107–114] | “可代他人买会员”的产品设计不等于允许未经认证的任意服务调用；缺少跨业务订单归属和权限边界。 |
| **匿名跳转登录可签发用户 Token** | `/User/hrefLogin` 被排除登录校验，只检查 userId 存在，随后调用 `JWTHelper.createToken()` 并重定向。[A6:57、A11:60–72] | 不是可靠 SSO；构成明显身份冒用代码路径。不能作为深知身份接入方式。Token 放跳转 URL 也需重新设计一次性、限时授权交接。 |
| **后台角色检查路径不匹配** | AdminInterceptor 仅注册 `/Admin/**`；VIP 商品写接口在 `/VipType/vipType`，未见方法级角色检查。普通 LoginInterceptor 只检验 JWT；前端 roles 不构成服务端授权。[A6、A16、A21、F10] | 按可见路径，普通有效登录身份可能调用商品管理接口，需服务端按操作校验管理员权限。未作全站渗透测试。 |
| **通知应答及异常可能吞错** | 微信解密失败返回 null 后仍返回 SUCCESS XML；支付宝固定 success；全局异常处理返回普通 ResultModel，未显式设置错误 HTTP 状态。[A7、A4:340–344、A22] | 不应仅凭 XML 判断 v3 必然重试失败：v3 看 HTTP 状态，200 本身可被认定已接收。这里主要风险是错误被成功应答、失去重试机会。须按渠道定义明确失败状态。 |
| **密钥资源打包形态需核实** | Git 树列有 `src/main/resources/wechat/apiclient_key.pem`，PaymentUtil 直接通过 ClassPathResource 读取；本轮未打开此文件。[A4:215–223、278–286、412–416] | 不能确认它是真实有效私钥；管理员应离线核实其来源、历史传播和有效性。若为真实凭据，需按机构流程处理／轮换；未来应改运行时 secret，不能复制到深知。 |

支付宝官方说明要求 precreate 通知验签并核对 App、收款方、订单和金额；微信官方要求使用通知原文与 Header 验签，JSAPI v3 调起使用 RSA。上述“缺少校验”的判断来自源码，官方说明用于核对期望契约。[支付宝预创建通知说明](https://aipay.alipay.com/article/2814)、[微信签名／验签说明](https://pay.wechatpay.cn/doc/v3/merchant/4012365352)、[微信 JSAPI 调起签名](https://pay.wechatpay.cn/doc/v3/merchant/4012365339)，核对日期 2026-12-10。微信通知成功／失败应答原则可参见[官方支付开发指引](https://pay.wechatpay.cn/doc/v3/partner/4012088031)。

其他可见工程欠账包括：每次请求构建渠道 HTTP Client、响应体读取前先 close response 的顺序、部分请求未显式配置超时、订单与通知对象直接打印日志；这些需要结合实际依赖及测试验证，不能作为“已知线上故障”宣称。旧 POM 还存在较旧依赖和 `RELEASE` 浮动依赖，接管前需要依赖审计与可复现构建；本轮未下载依赖、扫描 CVE 或启动项目。[A4:234–261、297–325、A23、A1]

### 5.6 商户接入资源：代码要求与实际拥有的资源分开

| 资源 | Abyter 源码要求 | 对深知的影响 |
|---|---|---|
| 微信商户身份 | appid、commercialNo（请求 mchid）、商户证书序列号及私钥、secretKey（用于证书管理和 AES 解密） | 体现直接商户模式；没有见到服务商 sp_mchid/sub_mchid 分层。能否复用需管理授权，不用读取值来判断。[A4:181–230、A6b] |
| 微信平台验签材料 | CertificatesManager 自动管理平台证书，SDK Validator 验出站响应 | 当前代码仍须补入站通知验签；深知同样须确认商户平台证书／支付公钥模式。 |
| 微信场景权限 | Native、H5、JSAPI 及 OAuth 相关代码分别存在 | 不能因已有 Native 自动认为 H5／JSAPI 已开通；公众号、AppID 绑定、网页授权／JSAPI／H5 域名等具体条件由管理员按所选产品确认。 |
| 支付宝应用 | 网关、appid、应用私钥、支付宝公钥、会员与内容通知 URL | 实际调用 precreate；现有应用是否具备深知 Page Pay 权限必须另查。[A4:348–404、A6a] |
| 固定通知入口 | 两个业务分别配置微信／支付宝 notify URL | 是平台→Abyter 的通知，不是 Abyter→外部业务的可选回调地址；新业务无法凭前端参数改变履约目标。[A4:188、272、361、391] |
| 运行与数据 | MySQL 订单／商品表，专知用户／内容 Mongo，外部 tool/API JAR | 没有独立 schema／迁移脚本和测试源码可确认；无法仅凭现有源码重建一个已验证服务。 |

尤其要先确认**产品权限差异**：Abyter 的支付宝 precreate 通常属于当面付扫码能力，深知当前是电脑网站支付。二者不能因同属支付宝而视为权限可互换；应用与实际业务场景需要平台审核确认。[支付宝官方产品区别说明](https://aipay.alipay.com/article/684)、[预创建与 Page Pay 区别](https://aipay.alipay.com/article/3399)，核对日期 2026-12-10。

## 6. backadmin、Abyter 与专知的关联：证据分层

### 6.1 已证实的源码关联

| 证据 | 结论强度 |
|---|---|
| backadmin 和 Abyter POM 均依赖 `release-zhuanzhi-tool:0.2` | 同一坐标的共享依赖；未核验运行 JAR 哈希，不能保证多年后同坐标二进制完全一致。[Z1、A1:204–213] |
| backadmin 的邀请码 Controller 调用 `VipService.insertVipTimeInviteCode()`；Abyter 付款后调用同一 API，再 `chargeVipTimeByInviteCode()` | **真实代码层面的会员业务关联。** Abyter 使用与专知后台邀请码一致的服务接口发会员时间。[Z3:99–105、A5:148–152] |
| Abyter `Application` 扫描专知用户和 tool 服务；UserApi 直接调用专知 DAO、验证／注册服务 | Abyter 不是仅识别任意外部订单号的无状态支付代理，而是嵌入专知身份业务。[A2:13、A11:3–9、142–166] |
| Abyter profile 使用 `vipExpiryDate`，并配置 user/zhuanzhi 两个 MongoTemplate | 与 backadmin 会员字段和专知内容模型相容；实际是否连接同一 Mongo 实例仍待确认。[A12、A14、Z6] |
| Abyter 管理订单页有指向 backadmin 用户详情的外部链接；收银成功页跳转专知 VIP 内容 | 有管理／浏览器导航层关联。本报告不复制实际地址；导航链接不是后端间支付 API 调用。[F6:70–73、F2:337–340] |

### 6.2 未证实的关系

- **未发现 backadmin 后端直接调用 Abyter 支付 HTTP API，也未发现 Abyter 后端调用 backadmin API 发会员。** 对给定 Java 源码做关联检索后，明确的发放路径是进程内共享 `VipService`，不是跨服务回调。前端指向 backadmin 的链接不能证明 HTTP 后端集成。
- 未提供专知用户站的“去购买”入口源码，因此无法确认用户平常从哪个页面跳转 Abyter、如何传 userId，以及是否在网关侧另做身份保护。
- 未读取数据库连接与运行配置，不能证明两个系统共享哪一个库、同一账号权限或线上是否部署在同一主机。
- 未提供 `VipService` 内部实现、专知 API 依赖源码和建库 SQL，不能完整验证邀请码幂等、VIP 期限累加规则或跨库原子性。Abyter 侧可见的先付后发、发放失败不恢复等风险仍成立，不能以“库里可能处理了”替代审计。

### 6.3 对原报告结论的修正

原报告关于 backadmin “缺少支付核心”的判断保留；应撤回把“没有见到核心支付”推广到全部实验室参考资料的含义。现在已经能还原：**Abyter 收银 → 支付渠道 → Abyter 更新订单 → 共享 VipService → 专知 VIP 时间权益**。缺失的是共享服务内部、部署状态和生产验收证据，而不是整条支付业务都无法定位。

对“课程平台”的描述也以实码为准：可确认会员及内容购买，不能确认完整在线课程履约。对商户是否可复用，仍需老师与管理员确认，新增仓库没有自动提供商业授权。

## 7. 深知 dev 基线：架构与真实完成情况

### 7.1 运行架构

```mermaid
flowchart TB
  U[登录用户] --> W[Next.js 设置页 / 结账弹窗]
  W --> B[同源 BFF / 身份转发]
  B --> F[FastAPI Billing API + Service]
  F --> DB[(PostgreSQL：订单 / 权益 / Policy / 审计)]
  F --> A[官方支付宝 Python SDK]
  F --> G[内部 Go Payment 服务]
  A --> AP[支付宝电脑网站支付]
  G --> WX[微信 API v3 Native]
  AP --> N[固定公共支付通知入口]
  WX --> N
  N --> V[FastAPI 渠道验证 / PaymentFact]
  V --> C[confirm：付款持久化]
  C --> H[fulfill：权益事务]
  H --> DB
  H --> E[共享 Agent Entitlements 分配能力]
  E --> R[后续任务 / Permit / Start 授权]
```

支付宝由 FastAPI 适配器直接使用官方 SDK；微信的 FastAPI Adapter 通过独立 Bearer 凭据调用内部 Go 服务。Go 服务只处理 SDK 下单、查询、通知验签解密，无用户、数据库或权益逻辑。Backend 承担所有账务及权益决定。这是现有明确职责边界，应保留。[S4–S8、S13:1–5]

### 7.2 购买到权益到账的实际时序

```mermaid
sequenceDiagram
  actor U as 用户
  participant W as Web/BFF
  participant B as FastAPI
  participant D as PostgreSQL
  participant P as 支付渠道适配/SDK
  participant E as 共享权益服务
  U->>W: 选择套餐并确认
  W->>B: POST /billing/orders（套餐、渠道；升级附报价）
  B->>D: 锁内检查权益、正式 Policy、未完成订单
  B->>D: 提交订单及价格/身份/权益快照
  B->>P: 事务外创建支付入口
  B->>D: 保存入口；失败保留订单供重试
  B-->>W: redirect_url 或 code_url
  U->>P: 人工完成付款
  P->>W: POST 固定通知地址（不是普通登录 BFF）
  W->>B: 保留原始字节与必要签名 Header
  B->>P: SDK 验签；微信另验签解密
  B->>D: confirm：匹配订单/金额/币种/渠道/模式/商户/App，提交 paid
  B->>E: fulfill：重新检查快照、期限及 Grant
  alt 可发放
    E->>D: 同事务更新权益、审计、completed
  else 业务冲突
    B->>D: 保留 paid/pending 及错误原因
  end
  B-->>P: 支付宝 success；微信 204
  U->>W: 查询支付 / 重试履约
  W->>B: POST /orders/{id}/refresh
  B-->>W: 本地订单和权益状态
```

这里平台通知经 Web 固定路由进入，而用户订单操作经过普通身份 BFF。回调不依赖用户 Cookie，也不把浏览器返回参数视为付款凭据。[S9、S10、S1:249–323]

### 7.3 能力成熟度表

| 能力 | 当前代码事实 | 验证层次与限制 |
|---|---|---|
| 商品及定价 | Basic 免费，Pro 1990 分、Research 4990 分，CNY，1 自然月，`test_price=True` | 演示价格；须正式审价，非生产售价承诺。[S3、S13:7–12] |
| 订单 | 保存用户、金额、渠道、模式、商户/App、Policy、业务快照及两个状态 | 有数据库模型和迁移，不代表生产迁移完成。[S2、S17] |
| 鉴权与归属 | 所有 Billing API 要求用户身份；订单只允许本人读取／操作；Schema 拒绝额外字段 | 前端不能提交价格覆盖后端金额。[S1:142–150、S11、S16] |
| 未完成订单 | 锁内复用同套餐待支付订单，保留原渠道；不同套餐阻止重复购买；paid/pending 阻止再次下单 | 降低重复付款；普通 pending 缺少到期取消路径，见后文。[S1:160–246] |
| 支付宝 | 电脑网站 Page Pay，RSA2；官方 SDK 锁定 3.7.1467；沙箱网关显式覆盖 | 异步通知路径存在；历史沙箱记录通过，正式商户未知。[S4、S18、S20] |
| 支付宝主动查单 | SDK 查询验签；交易不存在返回 None；成功结果因 SDK 缺乏收款身份字段而返回 `PAYMENT_QUERY_IDENTITY_UNVERIFIED` | **有查询代码，不具备成功查询自动入账能力。** 这是保守防错，不应直接去掉校验。[S4:76–90、S19:68–85] |
| 微信 | Go 官方 SDK v0.2.21，API v3 Native 下单／查单／通知验签解密；平台证书自动获取 | 前端新购禁选微信；模板 `WECHAT_ENABLED=false`，未找到真实微信闭环记录。[S6–S8、S12:112–113、S15] |
| 通知 | 固定渠道白名单，原始 body，微信必要 Header；校验订单六要素与交易号 | 支付宝返回 success，微信 204；业务待履约也确认接收。[S9、S10、S1:249–310] |
| 履约 | paid 独立提交，权益事务用保存点；行锁、已完成检查、审计操作 ID 防重复 | 业务失败保留 paid/pending；意外异常不丢付款事实。[S1:249–310、S22] |
| 会员 | 复用 `agent_owner_entitlements`；有限期续费，自然月；永久历史权益保护；Pro→Research 差价升级 | 单次购买／续费；不支持 Research 主动降级及自动续扣。[S1:32–98、269–310、S13] |
| 到期处理 | 查询／关键授权入口按需回落正式 Basic；未排空 Grant 时保留原因 | 无专门到期任务；高级权益过期后限制新授权，结算历史路径另处理。[S14、S23] |
| 用量边界 | 共享分配与跨 Revision 日余额，Permit/Start 截止不晚于订阅期限 | 不应因付款或升级重置已用和预留用量。[S13:35–45、S23] |
| 管理能力 | 正式 Policy 发布、赠予、停用、审计等沿用 Admin 体系 | 不是完整支付运营后台；Admin 不能因此对公网开放。[S13:27–43、S21:77–109] |
| 自动补偿、退款、账单对账 | Billing 文档明确无自动补偿调度器和退款实现；当前渠道边界无退款／关单接口 | **权益用量对账不等于支付账单／结算对账。** 财务闭环需要另外设计。[S13:46–49、S7、S1] |

### 7.4 订单与权益可靠性：应保留的设计

**支付事实先保存。** `confirm()` 的 session 结束后才调用 `fulfill()`；`session_scope()` 使用数据库事务。后者失败不会回滚已提交的 paid。需要解释给运营的是“款已收到但权益待处理”，不能让用户再次付款。[S1:249–310、S22:43–47]

**幂等依靠状态、锁和约束配合。** 订单行锁阻止并发重复发放；`fulfillment_status=completed` 直接返回；渠道＋模式＋交易号唯一；权益、审计、履约状态一起提交。审计的 `billing:<order_id>` 提供追踪键，不能只凭该字符串声称单独实现了数据库幂等。[S1:249–310、S2:9–12]

**履约不盲目覆盖管理员决策。** 下单保存原权益快照，付款后若发生停用、赠予或其他权益变化，履约重新核验并保留冲突；共享 `assign_policy` 校验正式 Policy 和未关闭 Grant。这样保护运行中任务，但也意味着必须有客服处理队列。[S1:183–218、277–310、S24]

**报价由后端重新计算。** Pro→Research 以剩余自然月价值计算差价，5 分钟有效；请求提交时间和摘要，后端锁内重算用户／权益／Revision／金额。摘要是 SHA-256，一致性检查依赖服务端重算，并不是带密钥的授权令牌。报价过期限制获取入口，不禁止已付款订单重试；升级保持原到期时间。[S1:47–98、205–218、284–286]

**防止 Mock 误入生产。** 模式默认为 disabled；Mock 要求显式开关和 development/test；生产 Compose 强制关闭 Mock；履约又检查一次。订单固定模式，换模式会拒绝不匹配的渠道操作。应保持这些门禁。[S8:27–46、S1:277–279、S25]

### 7.5 已有联调记录如何解释

2026-11-26 的工程记录称：本机沙箱、临时 HTTPS 通知隧道、人工钱包付款、异步通知 200、订单 paid/completed、单条权益审计以及页面确认均通过。[S20:5–14]

这是比单元测试更强的历史证据；但当时处于另一工作分支，价格和期限约定也与当前版本存在演进，不能把那次小额测试直接当作本次 `dev` 全量功能、当前演示价格、正式域名或生产商户的验收。文档提到的临时隧道是当时状态，本轮未检查其是否仍存在。

当前可识别的离线测试包括：支付宝真实 SDK 临时测试密钥签名与篡改拒绝、SDK 查单响应验证、微信内部原文转发、Go 通知密码学测试、数据库并发与履约回滚、期限及升级测试、Agent 双库授权用例。[S19、S26–S29] **本轮只阅读这些测试，未运行测试、未安装依赖、未访问任何数据库。**

## 8. 深知 dev 基线的具体缺口（feat 更新见第 14 节）

### 8.1 支付宝通知丢失时无法自动补单

**代码事实：** `query_order()` 在成功查单响应时主动拒绝产生 `PaymentFact`。`refresh()` 对 pending 依赖该查询；不能据此确认付款。通知成功是主要付款来源。[S4:76–90、S1:312–323]

**影响推断：** 若平台通知最终丢失、配置错误或被代理阻断，平台已收款而本地仍 pending；用户多次刷新也不能恢复。上线前至少必须形成经审定的可信查单方案，或由有权限人员在商户后台核验并通过受审计的恢复流程处置。不能把本地配置的 seller/App 填回查询结果来伪造“渠道已返回身份”，也不能通过手改数据库代替可追溯恢复。

**建议方向：** 审查官方接口完整原始响应与 SDK 映射、商户调用上下文的可信性，选择可明确论证的身份绑定方案；必要时在原 Adapter 内调整 SDK 使用方式。新的入账路径仍须复用 `confirm()` 和既有履约，不建平行授权逻辑。本轮不预先承诺某个新版 SDK 已解决问题。

### 8.2 成功确认通知后，待履约可能长期无人处理

**代码事实：** 业务 `EntitlementError` 被保存为 `fulfillment_error`，通知仍成功应答；没有自动补偿任务，用户可 refresh 重试。[S1:305–323、S9、S13:46–49]

**影响推断：** 不能依赖支付平台一直重发已确认通知。用户离开后，Grant 排空也不会自动保证发放；权益变更冲突更需要人工判断。上线最低要求是可检索的 paid/pending 清单、时长告警、明确处理人、审计与退款替代方案。自动重试可逐步补充，但有人负责的可验证处置闭环不能缺失。

### 8.3 普通待支付订单没有完整取消及过期闭环

**代码事实：** 普通 pending 订单会被复用并阻塞其他套餐；只有报价过期的升级 pending 在新建流程里本地设 closed。适配接口没有 close/refund；已有 payment 数据会直接复用。[S1:166–182、226–246、S8:19–24]

**影响推断：** 用户放弃订单或入口在渠道过期后，可能无法换套餐，也可能反复拿到旧入口。不能把本地 closed 等同于平台已关单。升级旧订单晚付与新单并存时，需要保留两笔收款事实，交由权益冲突处理／退款，不能简单丢弃回调。建议上线前补足渠道有效期、查单、关单、重取入口和晚到通知规则，至少明确并验证可执行的受控运营路径。

### 8.4 沙箱与生产共用 live 标签，切换须有迁移约定

**代码事实：** mode 只有 mock/live，支付宝沙箱也使用 live；订单保存商户/App，但没有独立 sandbox 环境字段。[S2、S4:35–37、S8、S13:156]

**风险推断：** 沙箱交易不能进入正式收入报表；切生产应用后旧订单通常因身份不匹配而拒绝，仍需定义历史订单可见性与未决处理。优先使用隔离环境／数据库和正式独立应用配置，保留历史记录；是否增加渠道环境维度应在实施评审决定，不清库、不把沙箱数据改成真实收款。

### 8.5 并发入口创建与大流量防护需要补测

**代码事实：** `prepare_payment()` 在事务外发起渠道创建，写入口时再锁订单，因此两个并发请求可能都进入创建调用；本地订单号保持相同。[S1:226–246]

**风险推断：** 本地复用订单不等于所有外部调用自动幂等，应按渠道验证同订单重试、超时后已创建、并发创建的行为及可恢复性。Go 内部限制 1 MiB，但 Next 回调和 FastAPI 都先读取完整 body；未见这两个入口自身的请求体上限。[S7:12–58、S10:16–20、S9:16] 公共代理需设置合理上限和超时，避免破坏正常签名通知；限流不得无差别阻断支付重试。

## 9. 四仓库 dev 基线对照与接入候选（本轮不定案）

| 维度 | backadmin | Abyter 后端＋前端 | 深知 dev | 对深知的判断 |
|---|---|---|---|---|
| 支付接入 | 未定位 | 微信 Native／H5／JSAPI；支付宝 precreate | 支付宝 Page Pay；微信 Native Adapter，前端禁选 | 可参考多端分流与产品权限经验；不把接口和商户产品混为一谈。[A4、F2、S4–S6] |
| 订单与可信入账 | 不提供 | MySQL 单状态、交易号、邀请码关联；通知校验有缺口 | 双状态、价格与身份快照、六要素核对 | 保留深知可靠性边界；Abyter 不提供可直接补齐的可信入账捷径。[A5、A7、A13、S1、S2] |
| 会员 | 邀请码管理、到期查询 | 支付后兑换专知 VIP 时间 | Policy Revision＋期限＋来源＋科研实际授权 | 参考业务解耦意图，不采用直接给专知 VIP 充值替代深知 Agent 权益。[Z3、A5、S24] |
| 商品运营 | 内容免费／上线配置 | VIP 价格／天数 CRUD，内容商品及购物车 | 商业 Catalog 固定代码配置 | Abyter 有深知未具备的商品运营界面，但角色权限和价格快照要重做。[A8、A16、S3] |
| 订单运营 | 无支付订单实现 | 用户／管理员订单查询、用户信息、月度收入图 | 用户近期订单，权益 Admin 与审计 | 可参考运营查单维度；统计不等于支付账单对账。[A17、A18、F6、F9、S11] |
| 支付恢复 | 无证据 | 本地轮询；无可见渠道查单／补偿／退款闭环 | 安全履约重试；支付宝可信查单尚缺 | 两者都须完善；不要为接旧系统丢掉深知 paid/pending。[A5、A7、S1、S4] |
| 安全 | Referer 认证放行风险 | 通知缺校验、匿名 Token 签发、后台角色路径缺口 | 固定原文回调、模式门禁、受限 Admin | 不迁移旧认证、通知及密钥打包方式。[Z7、A6、A7、A11、S8–S10、S21] |
| 生产证据 | 未提供支付验收 | 未发现本版本支付验收、测试源码或 schema | 有历史支付宝沙箱记录及测试源码 | 不能凭教师提及或页面存在宣布生产可用。[S20、第 2 节版本树] |

Abyter 对深知最实际的参考价值是：确认实验室曾接入的产品类型和所需管理角色、理解 PC／移动端／微信内支付差异、借鉴订单运营维度，并了解支付如何接上专知 VIP 服务。**能复用业务经验，不代表应复用其通知信任和事务策略。**

### 9.1 商户资源是否可能复用

**有可能，但源码不能授权复用。** 复用的是主体资质、商户产品权限、应用绑定和运维经验；不是复制旧私钥。应由商户管理员确认以下条件：

| 资源 | 可能帮助深知的条件 | 必须确认／边界 |
|---|---|---|
| 现有结算主体与商户账户 | 主体允许经营深知服务，收款及开票责任明确 | 账号可用状态、合同和产品权限、财务归属；不能因同实验室即默认授权 |
| 支付宝应用 | 具有电脑网站支付权限，网站及业务信息可覆盖深知 | 是否新建独立应用；正式 App/seller 绑定；普通公钥或证书接入模式与现有代码相容性 |
| 微信商户号及 AppID | Native 权限与有效授权绑定 | 普通商户／服务商模式；本代码为直接商户模式；是否仅开通其他产品 |
| 密钥与证书管理 | 管理员可配置专用应用凭据和运行时挂载 | 通过受控渠道配置，不放报告、聊天、仓库；评估隔离与轮换对旧站的影响 |
| 通知入口 | 新入口能稳定公网 HTTPS 到达指定回调 | 不覆盖旧应用通知配置导致旧站失效；共用应用时先确认路由规则和订单隔离 |
| 商户后台运营 | 已有负责人能查款、退款、下载账单、核对结算 | 权限分工与审计；仅给研发必要的脱敏结论和测试授权 |

微信官方当前接入准备要求确认 Native 产品权限与 AppID 授权绑定；API v3 官方文档区分平台证书和微信支付公钥。深知当前使用自动平台证书方案；若现有商户仅有公钥模式，不能只填环境变量就认为可用，应先适配官方 SDK 的对应模式再联调。[官方 Native 接入准备](https://pay.wechatpay.cn/doc/v3/merchant/4015614538)、[API v3 概述](https://pay.wechatpay.cn/doc/v3/merchant/4012081606)、[微信支付公钥易错点](https://pay.wechatpay.cn/doc/v3/merchant/4054257713)，核对日期 2026-12-10。

支付宝需要确认**当前应用本身**具有电脑网站支付生产权限；有商户号或能在沙箱下单并不充分。正式接入模式、网站及业务要求以商户控制台及平台审核结果为准，不在本报告凭空给出统一备案或资质结论。[支付宝官方应用权限说明](https://aipay.alipay.com/article/3470)，核对日期 2026-12-10。

### 9.2 Abyter 是不是可供其他业务调用的独立支付服务？

| 通用支付服务应明确的边界 | 当前 Abyter 提供情况 | 判断 |
|---|---|---|
| 独立进程和支付 API | 有 Spring Boot 和 Order/Notify 接口 | 独立部署能力存在，但依赖完整配置、schema、专知 JAR 和数据库。 |
| 调用方认证、应用／租户隔离 | 未见支付 API 的业务方密钥／签名；会员下单公开 | 不能将公开接口当成内部可信 API。 |
| 外部业务订单映射 | orderNo 由前端回传，缺业务应用＋业务订单幂等命名空间 | 无法保证多个业务／重试之间不混单；原库唯一约束未知。 |
| 金额／币种／商品契约 | 专知 VIP typeId、int 元、day；另一套内容商品逻辑 | 不支持直接无损承接深知自然月套餐和差价分报价。 |
| 业务结果通知 | 只有渠道→Abyter 的固定通知；付款后内部调用 VipService | 未见 Abyter 向 ShenZhi 回调的签名、重试、确认、版本化事件协议。 |
| 可验证查单／退款／对账 | 本地状态查询和本地收入汇总 | 无法作为渠道事实恢复与结算核对的替代。 |
| 调用业务拥有履约权 | 当前固定写专知 VIP 或内容订单 | 会绕开／无法触达深知 Policy、Grant、额度及审计。 |

因此，**“可独立部署的专知支付业务应用”可成立；“现成可供深知安全调用的通用支付网关”不成立。** 若老师所说的 Abyter 另有 API 平台版本，需取得该版本的接口文档、源码 SHA、运维归属和验证记录后重新评估。

### 9.3 原四仓库方案可行性、成本和条件矩阵（保留供讨论）

成本指相对改造与长期维护范围，不是未经需求确认的人日承诺。所有方案共同需要主体／产品授权、资金运营和正式交易验收。

| 方案 | 技术可行性 | 工程成本与外部依赖 | 主要风险 | 采用条件／结论 |
|---|---|---|---|---|
| A. 深知直接跳转当前 Abyter `/payment/:id` | 页面可展示，但只能服务现有专知用户／VIP，不能自然完成深知权益 | 表面低；一旦加入身份映射、订单联动和确认履约，实际明显增加；依赖旧站、共享库和两套库 | 匿名身份参数、旧回调不可信、款项与深知订单无可靠关联、付费只增加专知 VIP | **当前不可作为深知上线方案。** 只有目标本来就是售卖专知 VIP 且完成旧站安全修复时，才有另行评估意义。 |
| B. 深知 FastAPI 调当前 Abyter API，轮询后发深知权益 | 可写 Adapter，但本地状态不是可信渠道事实，当前 API 缺少安全／金额契约 | 中到高；需要改 Abyter，也需要深知映射与恢复；运维新增跨服务故障域 | 只把漏洞藏进后端调用，仍可能假收款、串单、重复履约；int 元不支持分 | **不能只套一层代理就上线。** 必须先修复 Abyter，并提供可靠外部业务支付契约。 |
| C. 将 Abyter 改造成实验室统一支付中心 | 技术上可行；当前不是已完成状态 | 高；需要统一负责人、服务认证、应用隔离、幂等、金额规范、支付事件 Outbox／重试、查单退款对账、部署升级及回归旧业务 | 多业务共享故障与资金责任；旧 VIP／内容耦合和跨库一致性；接管旧依赖风险 | 实验室明确需要多业务共享平台、愿意持续投入及维护时值得单独立项；不应作为深知首笔收款的隐含前置。 |
| D. 保留深知架构，经批准复用已有商户资源，参考 Abyter | 与现有实现最贴合；复用主体不要求使用旧应用或旧私钥 | 较低到中：集中补深知缺口；管理员确认权限／独立应用和绑定，运维维护深知服务 | 旧产品权限与深知 Page Pay 不匹配、共用凭据轮换影响旧站、财务核算混淆 | **原轮次的优先评审候选，本轮暂不定案。** 要求授权、资源隔离方案及第 10 节门槛通过；未获资源确认前不承诺可上线。 |
| E. 保留深知架构，新申请主体允许的商户／应用资源 | 技术上可行；仍沿用当前 Service／Adapter | 代码成本与 D 相近，外部资质／产品申请周期可能更长 | 审核进度及运维经验不足 | 旧资源不允许复用、权限不匹配或需要独立核算时采用；不必因此迁移到 Abyter。 |

**原轮次倾向 D／E 的理由（保留为候选比较）：** 深知已经有可靠付款确认、双状态、Policy 及 Agent 授权边界；Abyter 的现状没有补齐深知所缺的可信补单、退款与对账，反而要求额外修复通知和身份风险。该判断来自两个实现的差异，而非偏好某种语言或否定统一支付平台。

如果老师确认 Abyter 有维护中的修复版本，或要求统一资金平台，方案 C／B 可重新进入优先评审。需要比较真实维护成本和 SLA，而不是因旧系统“以前能付款”就省去可靠性验收。

### 9.4 如果最终选择统一平台，深知的最小业务边界

以下是方案研究中的拟议契约，**不是 Abyter 已有 API**：

```mermaid
sequenceDiagram
  participant S as ShenZhi FastAPI
  participant D as ShenZhi 订单与权益库
  participant C as 经改造并验收的支付中心
  participant P as 支付平台
  S->>D: 创建有金额/币种/Policy 快照的订单
  S->>C: 应用认证 + 本地订单幂等键 + 整数分金额
  C->>P: 渠道下单
  C-->>S: 支付中心订单映射及支付入口
  P->>C: 原文签名通知
  C->>C: 验签、订单事实核对、持久化支付事件
  C->>S: 已认证支付事件（带重试与事件幂等）
  S->>D: 核验映射/金额/渠道/环境后提交付款事实
  S->>D: 复用原 fulfill 和 Agent 权益分配
  S-->>C: 事件接收确认
  Note over S,C: 可信查单、退款事件、对账差异与历史恢复均须有契约
```

接入位置应是 FastAPI 的 integrations/service 边界，由 FastAPI 持有深知订单与最终权益履约；Web 只展示或跳转，不直接建立到 Abyter 的科研／账务业务逻辑。不能让支付中心跨库写深知权益，也不能让专知 `vipExpiryDate` 变成深知 Agent 的第二套授权来源。这与仓库现有 FastAPI 职责边界一致。[S1、S24、根 AGENTS.md]

## 10. 后续推进：按上线阻塞、工程完善、可暂缓分类

### 10.1 必须解决的上线阻塞

下表是**建议的发布门槛**，不是声称仓库已有这些能力。

| 优先项 | 需要完成的结果 | 主要责任／验收依据 |
|---|---|---|
| 正式收款主体与授权 | 确定谁卖、谁收款、谁退款、谁开票，以及正式渠道产品权限 | 老师／业务负责人／商户管理员；书面确认，研发不接收私钥到聊天 |
| 支付服务路线与版本 | 决定调用平台还是自持 Adapter，核实老师所说 Abyter 的真实部署版本／维护归属 | 若采用 Abyter，必须先解决第 5.5 节风险并通过第 9.2 节接口契约验收；若不采用，保留现有深知架构 |
| 商业套餐合同 | 正式价格、自然月、到期、续费、差价升级、退款规则与服务说明一致 | 业务＋研发；移出演示价格标识，核验 Catalog 与前端实际报价 |
| 正式部署与稳定通知 | 固定 HTTPS 域名、TLS、路由、原文/Header、证书文件权限、时间同步、生产禁 Mock | 运维＋研发；固定两条公共通知入口，其他 Backend/Admin 不公开 |
| 漏通知恢复 | 支付宝可信查单／受审计人工核款恢复方案 | 研发＋商户管理员；模拟通知丢失后仍能恢复或退款，不凭浏览器返回发权益 |
| 已付未到账处置 | paid/pending 清单、负责人、可重试项与人工冲突项、处理时限和退款兜底 | 研发＋运营；Grant 排空、管理员改权、策略失效等场景都有可操作结果 |
| 未付订单生命周期 | 放弃、过期、换套餐、超时重试、平台关单与晚付规则 | 研发；验证不会永久阻塞用户，也不会吞掉已收款事实 |
| 退款与收款核对 | 至少具备管理员在商户后台退款的流程、内部记录与权益处理；每日核对订单与平台交易／结算差异 | 财务／商户管理员＋研发；自动退款 API 可后补，人工退款闭环不可缺 |
| 生产发布与恢复 | 迁移、备份恢复演练、回滚、监控、告警、凭据轮换和负责人 | 运维＋研发；当前文档明确部署验收未等同完成。[S21:28–41、99–109] |
| 分层验收 | 当前 SHA 离线／隔离库测试 → 沙箱当前版本回归 → 授权后正式小额真实交易及退款／核对 | 记录版本、渠道环境、脱敏证据；本轮不执行 |

若选择支付宝单渠道首发，微信真实联调可不作为该范围的阻塞，但必须继续明确禁用和不宣传可用。若首发承诺微信，则公钥／证书模式适配、前端入口和真实支付验收均成为阻塞。

### 10.2 建议完善的工程能力

- 在现有 Billing Service／Adapter 边界内增加恢复编排与重试，不让 Web 持有业务账务逻辑。
- 增加支付专用运营视图：按订单和交易号检索，展示渠道核验、履约失败、退款关联、处理审计；复用受保护 Admin，禁止经公网 BFF 暴露。[S21]
- 建立支付核对任务与差异工单：平台已付本地未付、本地已付未履约、重复收款、退款状态不一致分别处理；与 Agent Token 对账分开。
- 保留最少必要的事件元数据（订单号、验签结论、平台请求追踪标识、错误分类与重试时间），禁止记录私钥、签名原文和完整用户交易载荷。
- 补充渠道并发创建、超时后成功、关闭后晚付、退款后重复通知、生产／沙箱切换的集成测试。对公共入口增加适当请求体上限、超时与告警。
- 为现有关键检查形成持续集成门禁；当前工程文档称没有 CI 门禁，本轮未开展 CI 建设。[S21:28]

### 10.3 可以暂缓的功能

自动续扣和签约代扣、多支付服务商抽象、优惠券及促销、复杂商品后台、发票自动化、用户自助退款、跨币种、分账、迁移专知 VIP 内容销售与兑换码系统。它们不应挤占可靠收款、发权益、退款和核对的最低闭环。当前自然月续费及升级已相对复杂，也可评审首发是否仅开放新购／同档续费，但收窄范围须经产品决定并落实入口和服务校验，不能仅改文案。

### 10.4 建议推进顺序与退出条件

1. **版本与资源确认。** 已拿到 Abyter 支付源码；下一步确认其实际部署 SHA、安全修复版本、共享 tool／专知 API 依赖源码和建库结构；完成主体、产品权限、资金归属及方案选择。退出条件：确定可信版本、责任人与可用产品，而不是继续泛泛寻找支付代码或直接收集旧凭据。
2. **评审现有设计与故障处置。** 以本报告的查单、pending 生命周期、paid/pending、退款及对账为主题形成具体实施范围。退出条件：每种资金状态都有恢复或退款路线。
3. **实施与隔离验证。** 另行授权开发，在 dev 基础上按仓库流程实现，使用临时测试密钥和显式隔离测试库。退出条件：重复／并发／篡改／故障场景通过，文档与当前行为一致。
4. **当前版本沙箱回归。** 固定测试版本和脱敏记录，验证新购、续费、升级（如首发开放）、通知丢失、履约等待和恢复。退出条件：通知与权益及实际 Agent 授权都验证，不只看收银台。
5. **正式小额验收与灰度。** 商户管理员授权并参与人工真实付款、到账核对和退款，运维验证正式通知、监控、备份与回滚。退出条件：负责人共同签署可发布结论；之后才开启面向用户的真实收款。

## 11. 下一次向老师及原项目维护人员确认的问题

请优先提供非敏感答案、文档或脱敏截图；不要把私钥、Token、密码、证书私钥或用户交易明细放入聊天与报告。

| 对象 | 具体问题 | 为什么影响下一步 |
|---|---|---|
| 老师 | 所说“Abyter 支付”是本次这两个提交的系统，还是另有维护中的支付中心版本？期望复用资源还是要求统一平台？ | 直接决定方案 D／E 与 B／C 的取舍 |
| 原维护人员 | 当前线上部署 SHA 是什么？第 5.5 节回调、身份和履约风险是否已有修复版本／验收记录？ | 不把旧提交的风险等同线上，也不默认线上已安全 |
| 原维护人员 | `VipService`、专知 API 0.2 的源码／构建版本、schema 与邀请码原子性在哪里？ | Abyter 会员闭环仍依赖仓库外核心实现 |
| 原维护人员 | 专知用户站如何跳转 Abyter？backadmin 导航与共享库在生产中是否连接同一套数据？有无反向代理认证或其他外部保护？ | 代码能证明业务关联，不能证明实际部署和保护条件 |
| 原维护人员 | Native／H5／JSAPI 和支付宝 precreate 哪些曾验收、哪些仍在线？查单、退款、支付账单核对由哪里完成？ | 已有入口／统计不证明所有产品和资金能力都完整 |
| 原维护人员 | 是否遇到漏通知、重复收款、权益发放失败、证书过期、退款和结算差异？如何发现与处理？ | 历史故障和运营经验可能比旧代码更有价值 |
| 老师／业务负责人 | 深知的正式经营和结算主体是谁？旧主体是否明确授权承接此业务？ | 决定能否复用商户，研发代码无法代替业务授权 |
| 商户管理员 | 支付宝电脑网站支付、微信 Native 是否已开通？应用可绑定什么网站／业务？是直接商户还是服务商？ | 核对现有 Adapter 是否匹配真实产品 |
| 商户管理员 | Abyter 的支付宝应用是否只有 precreate／当面付，是否也具有 Page Pay？是否允许深知业务使用？ | 避免把两个不同产品权限当成可直接复用 |
| 商户管理员 | 微信使用平台证书还是微信支付公钥？支付宝使用普通公钥还是证书模式？能否为深知独立应用／凭据？ | 决定是否要适配，不要求提供秘密值 |
| 商户管理员／运维 | 复用应用会不会影响旧站回调、密钥或订单？能否分离应用、命名空间及核算？ | 避免实验室旧系统受影响 |
| 老师／产品负责人 | 首发是否接受支付宝单渠道、主动购买？正式价格、周期、升级和退款规则是什么？ | 确定最小可验收范围 |
| 运维 | 正式域名、HTTPS、运行地区出网、通知可达、备份、发布与值班由谁负责？ | 部署文档并不等于线上验收 |
| 财务／运营 | 谁有查款、退款和下载账单权限？核对频次、客服承诺和失败处理时限是什么？ | 形成真正可运营的资金闭环 |
| 商户管理员／安全负责人 | Git 中私钥命名资源是否为真实历史凭据，是否仍有效、是否需要按内部流程处置？ | 只由管理员离线核实，不打开／传播该文件，不把旧私钥复制到深知 |
| 老师／数据负责人 | 后续可使用哪些脱敏资料、测试环境和 AI 工具？是否允许进一步审阅共享库及支付中心新版本？ | 延续本轮明确的数据处理边界 |

## 12. 核心源码与文档索引

下列链接指向本机文件。`S` 为深知 `dev`，`Z` 为专知 HEAD；冒号后的行号为证据起点，正文补充区间仅便于定位。源码版本以第 2 节 SHA 为准。A 为 Abyter Java 后端，F 为 Abyter Vue 前端。不存在实现的结论以版本树和检索范围为依据，不虚构文件行号。

| 编号 | 文件与定位 | 重点 |
|---|---|---|
| Z1 | [pom.xml](/D:/Projects/payment-reference/zhuanzhi-reference/pom.xml:8)（8–15、29–62） | Admin 身份、Java/Spring 版本、外部依赖 |
| Z2 | [Application.java](/D:/Projects/payment-reference/zhuanzhi-reference/src/main/java/ai/zhuanzhi/admin/web/Application.java:19)（19–23、48–53） | 扫描边界、自动配置排除、Filter 注册 |
| Z3 | [InviteCodeController.java](/D:/Projects/payment-reference/zhuanzhi-reference/src/main/java/ai/zhuanzhi/admin/web/InviteCodeController.java:66)（66–80、99–124） | 邀请码状态、外部 VipService、删除保护 |
| Z4 | [VipDocController.java](/D:/Projects/payment-reference/zhuanzhi-reference/src/main/java/ai/zhuanzhi/admin/web/VipDocController.java:111)（111–212） | 内容配置、保存、上下架 |
| Z5 | [VipResourceController.java](/D:/Projects/payment-reference/zhuanzhi-reference/src/main/java/ai/zhuanzhi/admin/web/VipResourceController.java:37)（37–87） | VIP 文件与存储边界 |
| Z6 | [UserController.java](/D:/Projects/payment-reference/zhuanzhi-reference/src/main/java/ai/zhuanzhi/admin/web/UserController.java:38)（38、66–70） | VIP 到期筛选及 false 分支问题 |
| Z7 | [LoginFilter.java](/D:/Projects/payment-reference/zhuanzhi-reference/src/main/java/ai/zhuanzhi/admin/filter/LoginFilter.java:27)（27–34、46–87） | CORS、参数日志、认证放行风险 |
| Z8 | [ExceptionController.java](/D:/Projects/payment-reference/zhuanzhi-reference/src/main/java/ai/zhuanzhi/admin/web/ExceptionController.java:11)（11–20） | Advice 注释及异常处理边界 |
| S1 | [Billing Service](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/billing/service.py:32)（32–332） | 报价、下单、支付确认、履约、刷新 |
| S2 | [订单模型](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/models/billing.py:9)（9–39） | 快照、状态、交易唯一约束 |
| S3 | [Catalog](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/billing/catalog.py:1)（1–8） | 演示价格及自然月商品 |
| S4 | [支付宝适配](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/integrations/payment/alipay.py:29)（29–107） | 密钥文件配置、Page Pay、查询限制、验签 |
| S5 | [微信 Python Adapter](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/integrations/payment/wechat.py:8)（8–38） | 内部服务调用与通知转发 |
| S6 | [微信 Go SDK 封装](/D:/Projects/Shenzhi-ResearchOS/apps/payment/internal/payment/wechat.go:61)（61–165） | 平台证书、Native、查询、验签解密及事实校验 |
| S7 | [Payment HTTP](/D:/Projects/Shenzhi-ResearchOS/apps/payment/internal/payment/http.go:12)（12–58） | 独立凭据、内部协议、请求体限制 |
| S8 | [Provider 契约与模式](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/integrations/payment/base.py:9)（9–46） | 可信事实、Mock/live 隔离 |
| S9 | [支付 Webhook](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/api/payment_webhooks.py:12)（12–20） | 公共通知与确认应答 |
| S10 | [Next 通知专用路由](/D:/Projects/Shenzhi-ResearchOS/apps/web/app/api/payment-notifications/[channel]/route.ts:6)（6–27） | 原始字节、签名 Header、固定路径 |
| S11 | [Billing API](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/api/billing.py:8)（8–57） | 用户接口及身份依赖 |
| S12 | [Checkout Dialog](/D:/Projects/Shenzhi-ResearchOS/apps/web/features/settings/components/subscription/checkout-dialog.tsx:38)（38–50、112–134） | 支付宝入口、微信禁选、单次购买提示 |
| S13 | [Billing 维护文档](/D:/Projects/Shenzhi-ResearchOS/docs/billing/README.md:1)（1–49、51–115、154–190） | 当前业务约定、通知部署、已知限制 |
| S14 | [到期生命周期](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/agent_entitlements/lifecycle.py:29) | 按需回落与 Grant 排空 |
| S15 | [Payment 配置模板](/D:/Projects/Shenzhi-ResearchOS/apps/payment/.env.example:1)；[Go 依赖](/D:/Projects/Shenzhi-ResearchOS/apps/payment/go.mod:5) | 微信默认关闭、参数、SDK 版本 |
| S16 | [请求 Schema](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/schemas/billing.py:17) | 套餐／渠道枚举、额外字段拒绝 |
| S17 | [029 迁移](/D:/Projects/Shenzhi-ResearchOS/apps/backend/migrations/versions/029_billing.py:11) | 到期字段、订单表、唯一约束 |
| S18 | [Backend 锁文件](/D:/Projects/Shenzhi-ResearchOS/apps/backend/uv.lock:34) | 实际锁定支付宝 SDK 3.7.1467 |
| S19 | [支付 Provider 测试](/D:/Projects/Shenzhi-ResearchOS/apps/backend/tests/test_payment_providers.py:21)（21–118） | 临时测试密钥、签名、查单限制、内部协议 |
| S20 | [2026-11-26 沙箱记录](/D:/Projects/Shenzhi-ResearchOS/docs/dev/records/billing/2026-11-26-alipay-sandbox.md:5)（5–16） | 历史沙箱验收及边界 |
| S21 | [部署说明](/D:/Projects/Shenzhi-ResearchOS/docs/engineering/deployment.md:28)（28–41、77–109） | 当前发布条件、Admin SSH 隧道与上线核验 |
| S22 | [数据库事务](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/core/database.py:43)（43–47） | session_scope 事务提交边界 |
| S23 | [权益授权服务](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/agent_entitlements/service.py:51)（51–64、181–182、354–356、490–493） | 活跃性、用量与期限限制 |
| S24 | [共享权益分配](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/agent_entitlements/assignment.py:15) | 正式 Policy、停用保护、Grant 排空 |
| S25 | [生产 Compose](/D:/Projects/Shenzhi-ResearchOS/infra/docker/compose.prod.yml:9)；[Backend 模板](/D:/Projects/Shenzhi-ResearchOS/apps/backend/.env.example:131) | 生产禁 Mock、默认支付关闭及沙箱配置 |
| S26 | [Billing PostgreSQL 测试](/D:/Projects/Shenzhi-ResearchOS/apps/backend/tests/test_billing_postgres.py:131)（131–348） | 归属、并发、回滚、通知、到期保护 |
| S27 | [会员补充测试](/D:/Projects/Shenzhi-ResearchOS/apps/backend/tests/test_billing_membership.py:148)（148–338） | 升级、报价、冲突、并发与恢复 |
| S28 | [Go Payment 测试](/D:/Projects/Shenzhi-ResearchOS/apps/payment/internal/payment/payment_test.go:44) | 内部认证、禁用启动、事实与密码学测试 |
| S29 | [Agent 双库测试](/D:/Projects/Shenzhi-ResearchOS/apps/agent/tests/integration/test_billing_execution_postgres.py:1) | 支付权益与真实授权路径集成测试源码 |

### 12.1 Abyter Java 后端索引

| 编号 | 文件与定位 | 重点 |
|---|---|---|
| A1 | [Abyter pom.xml](/D:/Projects/payment-reference/abyter-reference/pom.xml:14)（14–32、114–124、204–213） | Spring／Java、支付 SDK、专知共享依赖 |
| A2 | [Application](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/Application.java:13) | 扫描专知用户、tool 与 Abyter，独立启动入口 |
| A3 | [OrderApi](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/api/OrderApi.java:57)（57–71、79–158、184–186） | 公开会员收银、渠道分流、先外部后入库、本地查询 |
| A4 | [PaymentUtil](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/utils/paymentUtil/PaymentUtil.java:72)（72–167、181–344、348–416、485–509） | 微信 v3 风格接入、证书、AES、支付宝 precreate、私钥加载形态 |
| A5 | [PaymentOrderServiceImpl](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/service/impl/PaymentOrderServiceImpl.java:51)（51–156、160–197） | MySQL 订单、回调更新、VipService、状态及恢复缺口 |
| A6 | [WebConfigurer](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/config/WebConfigurer.java:41)（41–67） | 下单、状态、通知和跳转登录的匿名排除项 |
| A6a | [Alipay 配置绑定类](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/bean/Alipay.java:12)（12–31） | 配置名和通知类别；无实际值审阅 |
| A6b | [Wechat 配置绑定类](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/bean/Wechat.java:13)（13–90） | 商户、证书、OAuth 和多端配置字段；无实际值审阅 |
| A7 | [NotifyApi](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/api/NotifyApi.java:48)（48–145） | 微信只解密、支付宝未验签、会员与内容通知处理 |
| A8 | [VipTypeServiceImpl](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/service/impl/VipTypeServiceImpl.java:29)（29–78） | 商品 CRUD 与金额／天数核验 |
| A9 | [MilitaryOrderApi](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/api/MilitaryOrderApi.java:48)（48–114、147–154） | 内容下单、服务端算价、状态与下载入口 |
| A10 | [MilitaryOrderServiceImpl](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/service/impl/MilitaryOrderServiceImpl.java:58)（58–160、172–197） | 商品关系、付款更新、购物车与下载权限缺口 |
| A11 | [UserApi](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/api/UserApi.java:60)（3–9、60–92、142–166） | 匿名签发 Token、共享专知用户服务及注册验证 |
| A12 | [UserProfile](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/domain/UserProfile.java:11)（11–31）；[UserProfileDao](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/mongoDb/UserProfileDao.java:17) | profile／vipExpiryDate 及 Mongo 读取 |
| A13 | [PaymentOrderMapperExt.xml](/D:/Projects/payment-reference/abyter-reference/src/main/resources/mapper/PaymentOrderMapperExt.xml:6)（6–54） | 无条件状态更新、本地查单、邀请码关联、收入统计 |
| A14 | [UserServiceImpl](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/service/impl/UserServiceImpl.java:41)；[User Mongo 绑定](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/config/mongodb/UserDbMongoConfiguration.java:18)；[Zhuanzhi Mongo 绑定](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/config/mongodb/ZhuanzhiDbMongoConfiguration.java:21) | 专知身份校验和两个配置化数据源，实际连接未读 |
| A15 | [Order 请求模型](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/domain/Order.java:12)（12–26） | 客户端 userId/orderNo、int 元和 VIP 天数 |
| A16 | [VipTypeApi](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/api/VipTypeApi.java:16)（16–70） | 商品管理路由及公开商品列表 |
| A17 | [OrderManagerApi](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/api/OrderManagerApi.java:40)（40–71） | 管理员全部／本人订单查询分流 |
| A18 | [ChartServiceImpl](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/service/impl/ChartServiceImpl.java:29)；[内容订单统计 SQL](/D:/Projects/payment-reference/abyter-reference/src/main/resources/mapper/MilitaryPaymentOrderMapperExt.xml:41) | 统计本地成功订单，不是平台对账 |
| A19 | [PaymentOrderMapper.xml](/D:/Projects/payment-reference/abyter-reference/src/main/resources/mapper/PaymentOrderMapper.xml:9)（9–21、31–45） | DOUBLE 金额和订单写入字段 |
| A20 | [WXPayUtil](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/utils/paymentUtil/WXPayUtil.java:139)（139–174） | 旧 XML／MD5 验签工具；通知路径未调用 |
| A21 | [AdminWebConfigurer](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/config/AdminWebConfigurer.java:22)；[LoginInterceptor](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/config/interceptor/LoginInterceptor.java:32)；[AdminWebInterceptor](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/config/interceptor/AdminWebInterceptor.java:29) | 登录与管理员权限注册范围 |
| A22 | [GlobalDefaultExceptionHandler](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/global/GlobalDefaultExceptionHandler.java:17)（17–25） | 异常返回普通 ResultModel，未显式错误 HTTP 状态 |
| A23 | [HttpRequest](/D:/Projects/payment-reference/abyter-reference/src/main/java/com/core/abyter/utils/http/HttpRequest.java:25)（25–60） | OAuth 等调用辅助、未显式超时 |

### 12.2 Abyter Vue 前端索引

| 编号 | 文件与定位 | 重点 |
|---|---|---|
| F1 | [package.json](/D:/Projects/payment-reference/abyter-admin-reference/package.json:1)；[API Request](/D:/Projects/payment-reference/abyter-admin-reference/src/utils/request.js:9) | Vue/Vite、SDK、环境变量化后端地址；不读取 .env |
| F2 | [会员收银页](/D:/Projects/payment-reference/abyter-admin-reference/src/views/payment/paymentOrder/Index.vue:242)（191–213、242–347、378–438） | 路由身份、多端分流、整数元、轮询与跳转 |
| F3 | [Order API Client](/D:/Projects/payment-reference/abyter-admin-reference/src/api/order.js:3)；[Order Store](/D:/Projects/payment-reference/abyter-admin-reference/src/store/modules/order.js:12) | 前端到 Abyter 接口对应关系 |
| F4 | [前端路由守卫](/D:/Projects/payment-reference/abyter-admin-reference/src/permission.js:12)（12–49）；[支付路由](/D:/Projects/payment-reference/abyter-admin-reference/src/router/modules/payment.js:3) | 匿名收银页，不等于登录凭据 |
| F5 | [Router](/D:/Projects/payment-reference/abyter-admin-reference/src/router/index.js:46)；[README](/D:/Projects/payment-reference/abyter-admin-reference/README.md:1) | /vpay 基路径与普通 Vite 启动说明，无支付上线验收指南 |
| F6 | [订单管理页](/D:/Projects/payment-reference/abyter-admin-reference/src/views/order/orderManager/Index.vue:64)（64–138） | 用户信息、导航到旧后台、订单字段展示 |
| F7 | [退款空页](/D:/Projects/payment-reference/abyter-admin-reference/src/views/transaction/refundRecord/Index.vue:1)；[支付记录示例页](/D:/Projects/payment-reference/abyter-admin-reference/src/views/transaction/payRecord/Index.vue:1)；[课程空页](/D:/Projects/payment-reference/abyter-admin-reference/src/views/courseManager/courseProject/Index.vue:1) | 名称不能作为完整功能证据 |
| F8 | [购物车支付](/D:/Projects/payment-reference/abyter-admin-reference/src/views/military/shoppingCart/Index.vue:250)（250–310）；[个人内容订单](/D:/Projects/payment-reference/abyter-admin-reference/src/views/military/userOrder/Index.vue:184)（184–210） | 内容购买、轮询与请求下载链接 |
| F9 | [订单统计图](/D:/Projects/payment-reference/abyter-admin-reference/src/views/charts/orderCharts/Index.vue:38) | 本地收入／订单数统计 |
| F10 | [交易路由](/D:/Projects/payment-reference/abyter-admin-reference/src/router/modules/transaction.js:3)（3–43） | 前端 ADMIN 元数据、注释中的退款／支付记录项 |

## 13. 本轮交付与验证边界

前一轮四仓库交付只更新本报告，未切换分支、修改 remote、提交或推送。该轮参考仓库保持只读。本次新增分支的独立分析范围、静态验证与待确认事项见第 14 节。

前一轮交付前已检查 87 个本地文件引用的存在性与起始行号有效性、四个 Commit SHA、参考仓库工作树状态及报告脱敏文本；前一轮报告含 6 个 Mermaid 图，无私钥块或实际服务器 IP。上述检查是文档完整性检查，不是支付功能测试；三个参考仓库的建库、启动、SDK 联调、交易、退款和线上漏洞验证均未执行。

本轮不作“已可上线”结论。整合四仓库后的结论是：**Abyter 确实承载与专知用户和 VIP 服务关联的支付业务，但当前提交既不是可直接信任的通用支付网关，也不能证明线上现状；深知应保留已有合理的支付与权益基础，分别评审软件接入和商户资源复用，并先补齐资金异常处置、产品权限及正式验收。**

## 14. 本次补充：深知套餐管理合并分支及支付接入影响

### 14.1 分析版本、目标与差异范围

本节独立对照两个确定版本：

| 角色 | 分支／版本 | 完整 SHA |
|---|---|---|
| dev 基线 | 本地 `dev` | `ef43d9ea90fe81d5ad8835668905cdcdb0e0db0f` |
| 本次套餐管理实现 | 本地 `feat/plan-management-redesign` HEAD | `5ff10250fcf011a59efe0a9a595dffc60c57f1b0` |
| 合并前套餐分支父提交 | merge 第一父节点 | `0c00c50f78b380bb28331dfa35f35d6bba56d8b9` |
| 合并进入套餐分支的 dev | merge 第二父节点 | `ef43d9ea90fe81d5ad8835668905cdcdb0e0db0f` |

只读 Git 祖先检查确认 dev 是该 feat 的祖先；因此这是“feat 已吸收 dev”，不是“feat 的商品改造已经进入 dev”。用户告知该合并版本已在本地完成迁移冲突处理和 Docker 部署、尚未推送，本轮将其作为**用户提供的实施状态**，不连接数据库、容器或远程独立验收。不因本地部署完成而推导真实支付联调完成。

改造目标是保留 Basic／Pro／Research 三档和不可变 Policy，将高频套餐运营移到后台：模型／Skill 权限、Token 与 Skill 次数配额、多周期 SKU、展示文案、平台 Feature，并增加统一权益输出和同档自动追平。[N1] **设计文档包含目标与预期效果，本节以下仅把实码已落地的行为作为事实。**

`git diff dev feat/plan-management-redesign` 共 36 个文件，新增约 2972 行、删除约 98 行；A/M 记录中没有整文件删除。

| 范围 | 新增 | 修改／保留 | 对支付的作用 |
|---|---|---|---|
| 商品与订单 | `BillingPlanProfileRow`、`BillingPlanSkuRow`；Admin 商品及订单视图 | BillingOrder 增 nullable sku_id；catalog.py 扩展 DB 初始数据；Billing Service 支持 DB 定价 | 价格与周期不再只由固定 Catalog 决定。[N2–N5、N12] |
| Policy 运营 | `PlanVisualEditor`；可视化预览／发布 API | 旧 JSON 导入保留；plans/admin/schemas 扩展；PlanRelease 新增 rollout 和发布元数据 | 权限版本与商品价格分开维护。[N6、N7、N12] |
| 权益读口 | `/api/v1/entitlements/me` | assignment/lifecycle/service、旧 v2 额度读口仍保留 | 新统一快照不代替后端实际授权。[N8–N10] |
| Agent 能力目录 | `/internal/v2/management/capability-export` | management_catalog、Backend Agent Management Client | 提供可发布的真实能力身份和依赖，不是支付服务。[N13] |
| Web | `useEntitlements()` 与统一响应类型 | SKU 选择、动态文案、结账传 sku_id、用量遍历；旧订阅 API 仍使用 | 用户选择 SKU，后端仍掌握金额。[N11] |
| 迁移与测试 | `032_plan_management_and_skus`、`038_merge_plan_management`、新套餐单测 | 原订单与历史权益迁移保留 | 兼容历史空 sku_id；测试不等于完整支付验收。[N14、N15] |
| 支付渠道 | 没有新增／删除 Provider | `integrations/payment/`、整个 `apps/payment/`、payment_webhooks.py、用户 api/billing.py 与 dev **无差异** | 未接入 Abyter，渠道签名、PaymentFact 与确认边界未更换。[N16] |

原先硬编码的商业文案／单价职责部分迁入 DB，但 `CATALOG` 和默认值仍存在，不能写成“所有硬编码已删除”。另有一项 read_paper 字段别名相关测试变动，不属于本次支付重点，不扩展评审。[N3、第 14.1 节 Git 差异范围]

### 14.2 套餐、商品、Policy、用户权益、订单的新关系

```mermaid
flowchart LR
  P[固定 plan_id：basic / pro / research] --> PROFILE[BillingPlanProfile：文案 / Benefits / Features]
  P --> SKU[BillingPlanSku：价格分 / 币种 / 月数 / 启停]
  P --> RELEASE[PlanRelease：当前 Policy Revision / auto_rollout]
  RELEASE --> POLICY[不可变 Policy：能力 / 配额 / 模型预算]
  SKU --> ORDER[BillingOrder：plan_id + sku_id + 金额 / 期限快照]
  POLICY --> ORDER
  OWNER[OwnerEntitlement：当前 plan / Policy / 到期 / 来源] -->|原权益快照| ORDER
  ORDER -->|可信支付后 fulfill| OWNER
  RELEASE -.满足条件时惰性追平.-> OWNER
  OWNER --> GRANT[实际 Agent Grant / Permit / Start]
  PROFILE --> READ[统一权益 API 的当前展示与 Features]
  OWNER --> READ
```

| 概念 | feat 权威数据及用途 | 不应混淆的边界 |
|---|---|---|
| 套餐档位 plan_id | 仍固定三档；关联 Profile、SKU、Release 和 Owner | 不是任意动态商品类型，也不是第三方商户商品 ID。 |
| Profile | `billing_plan_profiles` 保存双语文案、benefits_json、features_json | 可变；不是不可变 Policy，不作为模型／Skill 调用授权的替代。[N2、N8] |
| SKU | `billing_plan_skus` 保存 plan_id、billing_cycle、1–12 月、整数分价格、CNY、原价、角标、enabled、标准月付标记 | 同档不同周期售卖选择；不是一套独立权益，也不决定付款后调用哪些模型。[N2、N4] |
| Policy／Release | 不可变 Policy 保存能力／配额；Release 指向各档当前版本，附 auto_rollout、发布人和说明 | 发布价格和发布 Policy 是不同操作，没有统一“商品发布版本”事务。[N6、N7] |
| OwnerEntitlement | 唯一当前用户状态：plan_id、policy_revision、enabled、expires_at、source | 购买、管理员赠予和系统生命周期共用现有分配能力；没有迁移为 Abyter VIP。[N9、N10] |
| BillingOrder | plan_id＋可空 sku_id＋固定 Policy Revision；保存 amount/currency、snapshot、商户／渠道／模式及两类状态 | **sku_id 不是外键，也不是履约时重新查商品的指令。** 历史订单应靠自身快照解释。[N2、N4] |

具体数据库约束仅包括 SKU 正金额和 1–12 月等；“每档恰好一个启用标准月付 SKU”由后台更新服务检查，未见数据库部分唯一约束或对两档标准价高低关系的约束。后台更新为全量目录：遗漏旧 SKU 会删除，已有 SKU 可修改所属 plan_id；旧订单因无 SKU 外键而保留，但商品身份历史如何展示仍需业务约定。[N2:51–69、N4:478–534]

初始迁移只种入 Pro／Research 两个标准月付 SKU（1990／4990 分），季度／年度是**支持配置**，不是默认都已发布。`test_price=True` 仍来自默认 Catalog；不能因价格改为 DB 就宣称已经切为正式售价。[N3、N14]

### 14.3 最新链路：各阶段权威来源、职责和状态

| 环节 | feat 实际行为／权威来源 | 状态与代码 |
|---|---|---|
| 1. 定义可授权套餐 | Admin 从 Agent 导出真实能力身份，按档选择模型／Skill、Token 和日／月次数限额；后台构建三档 Policy | 预览生成 diff；可视化发布创建 approved、非 test_only 的不可变 Policy 并更新 Release，记录审计。[N6、N7、N13] |
| 2. 定义可销售商品 | Admin 独立保存 Profile 与 SKU；付费档每档须有一个启用的标准月付 SKU，1 月且 billing_cycle=monthly | 没有单独商品 draft/published 状态；enabled＋正式 Policy 是否已发布共同形成可购判断。[N4:119–177、478–546、N5] |
| 3. 用户选择 | Web 从 `/billing/plans` 取动态文案、当前已发布能力摘要、启用 SKU、价格／周期；可选择月／季／年等 SKU | 普通购买传 plan_id、channel、可选 sku_id；不传任意金额。升级仍走 quote。[N4:119–177、N5、N11] |
| 4. 确定普通购买／续费价 | Backend 锁内查所选 SKU，验证存在、启用、属于请求 plan；未传 SKU 则标准月付优先，再首个启用 SKU，最后有静态 Catalog 兜底 | amount_fen/currency/duration_months 进入订单快照；不能表述为“所有异常必定拒绝下单”。[N4:226–256] |
| 5. 确定差价升级价 | Backend 读取 Pro 与 Research 的**当前启用标准月付价**，按原到期日反推剩余自然月价值折算；原 5 分钟报价和摘要重算保留 | 金额至少 1 分，保留原到期时间。不是目标年付 SKU 的总价，也不按原实付折扣计算。[N4:49–115、307–319] |
| 6. 建本地订单 | 锁内核验未完成订单、原权益、正式 Policy。新购／升级选当前发布 Revision；续费选 reconcile 之后 Owner 的 Revision | 保存 sku_id、价格、月数、原权益快照及渠道身份，先提交 pending/pending，再在事务外生成渠道入口。[N4:258–348] |
| 7. 第三方支付 | 现有 Provider 接收已落库订单，使用 order_id／amount／currency；支付宝还是 Page Pay，微信前端仍禁选 | 只处理支付入口／交易事实，无商品定价或权益写入权；本分支未调用 Abyter。[N16、N11] |
| 8. 支付确认 | 验签后的 PaymentFact 与订单的渠道、模式、金额、币种、商户、App 严格相等，交易号校验；独立事务提交付款 | 进入 paid/pending；不因商品后续改价重算金额。[N4:352–369、N16] |
| 9. 会员履约 | 锁订单和 Owner，精确比较 owner_snapshot，再以订单固定 Revision 调 `assign_policy()`；普通购买／续费按 snapshot.duration_months，历史 duration_days 兼容 | 权益、审计与 completed 同事务；业务冲突保留 paid/pending 和原因，不改用最新 SKU 或当前发布 Policy。[N4:372–412、N9] |
| 10. Agent 授权与后续追平 | 授权依赖 Owner 当前有效性及 Policy；新规则支持 Skill 自然日／月次数，共享窗口用量跨 Revision 聚合 | 自动追平遇未关闭 Grant 返回 ROLLOUT_PENDING_DRAIN，保留旧版本／期限；无阻塞时切同档新 Revision。付款不是绕过 Grant／预算／配额门禁的凭据。[N7、N9、N10] |

```mermaid
sequenceDiagram
  participant A as Admin
  participant B as FastAPI
  participant D as 业务 DB
  participant W as Web
  participant P as 渠道 Provider
  participant G as Agent 授权
  A->>B: 预览并发布三档 Policy
  B->>D: 新 Policy + 更新 Release / auto_rollout
  A->>B: 独立保存 Profile + SKU 定价目录
  B->>D: 校验标准月付与审计后提交
  W->>B: plans / subscription / entitlements/me
  B->>D: 读取目录；reconcile 可惰性追平 Owner
  B-->>W: 当前权益、可购 SKU、展示价格
  W->>B: 创建订单（plan_id、sku_id；升级附 quote）
  B->>D: 权威定价并固化金额 / 周期 / 原权益 / Policy
  B->>P: 使用已落库订单创建支付入口
  P-->>W: 用户钱包支付入口
  P->>B: 验签后的通知事实
  B->>D: 核对订单事实并独立提交 paid
  alt 原权益快照仍匹配且允许分配
    B->>D: 固定 Policy + 快照期限 + 审计 + completed
  else 快照变化 / Grant 等冲突
    B->>D: 保留 paid/pending 与错误原因
  end
  G->>B: 请求授权
  B->>D: 活跃性 / Policy / 配额 / reconcile
  B-->>G: 原有 Grant / Permit 机制
```

**职责判断：** Profile／SKU 维护目前位于 Billing Service；Policy 发布位于 entitlements admin；二者共用 `admin_lock` 协调，但分开提交。新增统一 GET 读口也会调用 `reconcile_owner`，所以“只读契约”表示业务消费侧不能任意写权益，**不表示请求完全不产生数据库生命周期写入**。[N4、N6、N8、N10]

### 14.4 套餐修改如何影响订单和已购权益

| 变更／场景 | feat 当前行为 | 对支付接入的约束或待评审点 |
|---|---|---|
| SKU 改价或改月数后创建新普通订单 | 读取当前 DB SKU，快照新金额／月数；新价格不会重写旧订单 | 渠道接收新订单固定值，不读 Abyter 的 VIP 商品价。普通购买没有价格版本／expected_amount 二次确认，见下方。 |
| 同一 SKU 的已有待支付单，原权益未变 | 不重写旧价格、期限；继续使用原订单和入口 | “改价仅对新订单生效”在金额／期限层面成立，但不等于所有待支付单都必定可继续履约。[N4:285–348] |
| 同档换 SKU，旧单尚无 payment 数据 | create_order 可把旧单本地关闭并建新单 | 只是本地 closed；若旧渠道创建实际成功但响应丢失，仍有晚付风险；无平台关单闭环。[N4:285–288、N16] |
| 同档换 SKU，旧单已有支付入口 | 复用旧单、旧金额／周期／渠道，不按新 SKU 创建 | Web 也只按 plan_id 找 pendingOrder，并优先直接调用旧单 payment；选择年度不必然买到年度。[N4:285–305、N11] |
| SKU 停售／删除 | 新请求明确指定该 SKU 会被拒绝；按旧 order_id 获取入口和履约不重新检查当前 SKU | 旧单仍可按原约定处理；不能让渠道因商品已删就拒收真实付款通知。新建请求与恢复旧单的资格判断不同。[N4:235–237、329–412] |
| 发布新 Policy，但 Owner 还未追平 | 已有订单固定 Revision 和原权益快照；若仍匹配可履约旧 Revision | “订单固定 Policy”成立；履约不自动改用当前 Release。[N4:283、385–399] |
| 发布后 Owner 被统一 GET／订阅查询／授权入口自动追平 | Owner.policy_revision 改变；订单快照包含原 Revision，精确比较会冲突 | 获取入口可能 ENTITLEMENT_CHANGED；已付通知能保存 paid，但发放保留 pending。不能把安全冲突当支付失败，更不能让用户再付一笔。[N4:26–31、337–339、385–386、N10] |
| 新续费前发现 auto_rollout 新版本 | create_order 先 reconcile，再取 owner.policy_revision 作为续费 Revision | dev 的“续费始终固定原有旧 Revision”须改为“固定下单时 reconcile 后的 Owner Revision”。有未关闭 Grant 时 rollout pending 会阻止 quote/create，未打断旧任务但会影响购买可用性。[N4:273–284、N10] |
| 改标准月付价，升级报价尚未建单 | 创建订单按报价时刻＋当前标准价重算，金额变更通常导致 QUOTE_CHANGED | 要求重新取得并确认报价；不是五分钟内任何价格变化都照单全收。[N4:49–103、307–316] |
| 升级订单已持久化后再改价 | 金额／保留到期日使用旧订单快照，晚回调不按当前价重算 | snapshot.duration_months／sku_id 并不表示另赠目标 SKU 的月份；action=upgrade 时仍只切档、不延长到期。 |
| 改 Profile Features／文案 | 统一 API 按当前 Owner.plan_id 读当前 Profile；订单不保存对应文案／Feature 版本 | 对存量用户可立即变更；不受 Policy auto_rollout 或 Grant 排空控制，不能笼统称所有权益均按订单快照冻结。[N8:43–49、N4:298–305] |
| 历史订单 sku_id 为空 | 字段允许空，未回填；仍按原快照月数或固定天数履约 | 不能因没有 SKU 就重新选当前月付产品或重算价格。[N2、N4:192–206、393–397、N14] |

**重要语义：** 新分支实现的是“订单金额／期限和 Policy Revision 固定，Owner 后续可以同档追平”，不是“购买后所有展示、平台 Feature 和能力永远不变”。同档追平没有只允许能力增加的检查，代码也可能发布减配版本并追平；这属于应由业务确定的付费权益变更规则，当前不能把它称为纯“升级赠送”。[N6:261–342、N10]

### 14.5 对 Abyter 渠道能力及商户资源复用的影响

本次用户提出的研究方向是：深知继续拥有用户、商品／套餐、订单、订阅、权益，只研究 Abyter 渠道接入经验和获准商户资源。**套餐改造没有要求推翻这个方向，反而更明确了哪些决定必须留在深知。** 这不等于已经决定调用 Abyter 服务，亦不等于无需管理员确认资源。[N2–N10]

| 需要遵守的规则 | 本次结论 |
|---|---|
| 普通支付金额 | 来自深知后端生成并保存的订单 amount（整数分）；新单通常源于 DB SKU，旧单源于历史快照。渠道端不得拿 typeId／day 到 Abyter 再算一次。 |
| 升级支付金额 | 来自深知 quote＋锁内重算，不等于当前所选 Research SKU 全价。Provider 不知道剩余月份、管理员赠予价值或退款规则。 |
| 套餐关联 | 深知 order_id 是渠道 out_trade_no 的来源；plan_id／sku_id／Policy 留在深知账务中。若另有支付中心，需要可核验映射和幂等，不能让它直接写 Owner。 |
| 商品变化 | 已创建订单金额／周期不随目录重算。SKU 停售、删除或被重新配置不抹掉旧订单收款事实。 |
| 发放哪些权益 | 由深知订单固定 Policy、原权益快照、期限和 assign_policy 决定。Abyter 的 VipService／vipDay 不能替代。后续自动追平属于深知生命周期。 |
| 多周期 | Provider 不需要新增季度／年付 API，只接收已确定金额；月数是深知履约参数，不能由支付成功通知任意决定。 |
| 安全 | 原文验签、订单身份／金额匹配、双状态、幂等与已付待履约恢复必须保留。已有 Abyter 风险结论不因深知加 SKU 自动消失。 |
| 商户资源 | 仍需确认 precreate 与 Page Pay 产品权限、直接商户／服务商、公钥／证书模式、应用和旧站隔离；商品管理改造不赋予任何商户授权。 |

**现有 Payment Provider 接口仍适用。** 本分支没有改变 `create_order(order)`、`query_order(order)`、`verify_notification(body, headers)` 和 PaymentFact；适配器读取的是稳定订单字段，已可承载不同 SKU 金额。仅为多周期销售，不需要把 SKU 定价或 Policy 发布塞进 Provider。[N16、N4:329–369]

**现有内部接口是否要增加：** 支付服务与套餐服务之间已经通过同一 Backend／数据库和业务 Service 协作，没有因这次分支必须引入新的网络接口。后续可能需要的调整集中在业务一致性：普通订单的价格确认版本、按 SKU 恢复旧单的契约、自动追平与待履约冲突规则、Feature 权益承诺。它们首先应在深知 Service／Schema 内讨论。是否新增 Abyter Client、独立平台 API 或事件协议，应等方案确认；第 9.4 节仍只是候选契约图。

### 14.6 支付业务核心逻辑待讨论事项（静态发现，不在本轮修复）

以下不是该分支全量代码评审，只列直接影响后续收款／履约设计的边界。

1. **价格确认与后台实时改价。** 普通购买 modal 展示已取得的 SKU 价格，提交时后端读取当前 DB；请求没有价格版本／expected_quote，成功后会直接跳支付宝。因此“拒绝前端改金额”已具备，“用户看到旧价而后台刚改价时必须再次确认”尚未具备。应讨论价格变化后重确认还是锁定报价；不能由渠道自行猜测。[N5:17–22、N4:235–256、N11 checkout:37–68]
2. **SKU 切换与旧单展示。** Web 按套餐找 pending，不按 SKU；结账金额优先取旧订单，但周期取当前 sku／plan，BillingOrder TS 类型也未纳入后端已返回的 sku_id／duration_months。可能出现“旧月付金额＋当前年付周期文案”。需先确定继续旧单还是显式切单，不能靠支付入口迁移解决。[N11 billing:29–37、checkout:39、65–68、subscription:167–173]
3. **Policy 自动追平与订单快照的冲突。** 一次统一权益 GET 就可能改变 Owner Revision，令旧 pending 或 paid/pending 订单无法继续履约；现有精确快照保护是有意防止覆盖用户状态，但未专门区分“同档系统 rollout”与管理员改权。应决定允许怎样的等价迁移、如何保留审计和防重放；本报告不建议直接删掉快照比较。[N4:295–296、385–386、N8、N10]
4. **“按订单发放”与“同档存量追平”是否允许减配。** 新订单固定 Revision，但之后可追平任意同档正式发布版本；Profile Features 又即时生效。必须明确付费期内商业承诺及版本变更规则，再决定是否冻结更多资料。不要把不可变 Policy 误解为用户永不换版本。[N6、N8、N10]
5. **标准月付基价和异常目录。** 服务检查每档标准月付存在，但没有 Research 标准价必须大于 Pro 的验证。价差零或负时公式最终仍取至少 1 分；原先固定价差下不突出的情况现在可以由后台配置触发。是否允许此类定价应显式决定。另有 SKU 缺失时静态价格兜底、整表为空时自动种入默认商品，是否对商业异常应拒绝而非兜底也待评审。[N4:66–87、235–256、489–496、N3:82–96]
6. **统一读口的落地程度。** 设置页已使用统一 Hook，但订阅状态、到期日和购买按钮仍依赖旧 `/billing/subscription`；用量页在统一接口错误时回退旧 v2 读口。该 Hook 在本版本主要供设置页使用，不能把设计文档中“全站模型／Skill／功能入口均已统一切换”当已完成事实。Features 的存在／返回也不证明 knowledge_graph、private_paper_limit 等入口已执行服务端授权。[N8、N11、N1]
7. **新增只读运营查询尚不等于资金异常闭环。** Admin API 已能按邮箱／订单号／用户和支付／履约状态筛选；当前面板有支付状态筛选、显示履约原因，没有退款、人工确认付款、恢复履约或平台对账操作，UI 也未接入 fulfillment_status 筛选控件。原“无订单后台”需撤回，但“缺少异常处理闭环”仍成立。[N4:549–598、N5 Admin API、N12 Orders]
8. **发布风控流程变化。** 可视化发布的审批引用字段变为可选，服务直接把生成 Policy 标为 approved／非测试，模型预算可继承或使用默认模板；旧 JSON 发布仍要求审批。后续不能沿用 dev 文案声称所有发布入口都强制两项审批。是否接受现有默认预算及审核流程、如何与正式收款责任匹配，需要负责人评审，不由本次支付研究判定。[N6:153–165、293–342、345–380、N7 schema]

其中 1–5 项尤其适合下一轮逐项确认核心业务规则；本轮只记录可复现的代码推导，未通过实际 HTTP、数据库或钱包交易演示这些场景。

### 14.7 哪些规则保持不变，哪些旧结论要修正

| 原报告 dev 结论 | feat 最新口径 |
|---|---|
| 价格是代码中的 19.90／49.90，只有单月 | 改为 DB SKU 多周期；这两个金额仍是初始值／兜底，不能代表当前 DB 的运营价格。 |
| 没有商品后台或支付订单运营查询 | 已新增商品定价／文案／Feature 管理和只读订单查询；仍无完整退款／补偿／支付核对。 |
| 日额度固定、主要单一 Token 展示 | 可视化配置按档模型、Skill、Token；支持 Skill 日／月次数，用量页读取多规则。 |
| 发布新 Policy 不自动影响存量用户 | auto_rollout 默认开启，同档符合条件时惰性追平；不是后台立刻批量强切，Grant 未关闭则等待。 |
| 续费固定用户原 Revision | 固定下单时 reconcile 后 Owner Revision；可能已是追平的新版本。 |
| 同套餐待支付单一律复用 | 多数保留；无 payment 数据且 SKU 不同的普通单可本地关闭重建；有入口仍复用，前端还会提前直接恢复旧单。 |
| 会员权益全部由固定 Policy 表达 | Agent 能力／配额仍在 Policy；Profile Features 和文案可变、即时按档返回，不是同一版本化实体。 |
| 支付宝回调、微信 Go 服务、Mock 门禁 | 没有改动，仍适用；微信新购入口禁用、支付宝可信查单补单缺口仍在。 |
| 付款／履约分离、交易唯一性、本人订单、防客户端金额注入 | 保留；Provider 不拥有 SKU 或权益决定权。 |
| 自然月、历史固定天数、永久高级权益保护、手动续费、禁止 Research 降级 | 保留；多周期仍通过既有自然月工具计算，不是自动续扣。 |
| Grant 排空、配额不因付费刷新、停用保护 | 保留；用量聚合从 daily_balance 扩为按规则／窗口的 pool_balance，购买不能清空日用量或 Skill 计数。 |

深知 `docs/billing/README.md` 本次与 dev 无差异，仍描述旧 Catalog 和发布／订阅部分行为；`docs/admin/plan-management-redesign.md` 又混有“设计目标”。后续实施／合并时需要同步有效维护文档。本轮按用户要求只更新研究报告，不修其他文档或业务代码。[N1、N16]

### 14.8 尚未合并、未确认与验证边界

**已静态确认：** feat HEAD 为 5ff10250 完整 SHA；它包含当前 dev；36 文件差异；支付 Provider／回调无差异；本轮开始已跟踪工作树干净，未切换分支。Alembic 文件只用 AST 读取 revision/down_revision 声明，没有导入或执行迁移；修正到同时解析普通／类型注解赋值后，图中无重复 Revision、无缺失父节点，唯一 head 为 `038_merge_plan_management`。其父节点是 `032_plan_management_and_skus` 和 `037_merge_usage_translation`；032 的父节点为 031。**这只证明源码迁移图收敛，不证明任一数据库已经处于该版本。**[N14]

**测试证据：** 新增 test_plan_management_redesign.py 主要使用 `_FakeDb`、AsyncMock，覆盖自然月 Skill 窗口、可视化发布 diff、模拟 Grant 阻塞／恢复、pool_balance 及多周期目录更新约束。没有据此证明“年度 SKU 下单→真实渠道支付→并发通知→跨版本履约→Agent 执行”已验收；本次未运行测试、构建、迁移、Docker 或任何支付请求。[N15]

**仍待团队确认：** 本地尚未推送为用户提供状态，本轮不 fetch／push；dev 未包含本次 feat 差异；正式合并、首发 SKU／价格、自动追平是否允许减配、价格改动确认、Feature 承诺、旧单 SKU 切换、已付冲突补偿，以及 Abyter 接入形态都未由本报告确定。用户所述 Docker 部署不改变这些评审状态。

**对原方案判断的更新：** 新增商品后台与统一权益能力减少了“借 Abyter 商品／会员后台”的必要性；原 Abyter 安全、身份耦合、整数元金额及商户产品权限结论仍有效。但本轮只判断边界相容性，不把“更适合保持深知业务权威”进一步替用户定成某种调用架构，也不开始开发。

本轮文档验证已检查报告中 64 个深知本地引用的文件存在性／起始行号，确认文本无乱码替换字符、实际服务器 IPv4 或私钥块；整份报告现有 8 个 Mermaid 图。Git 状态复核显示仍在原 feat 分支与原 HEAD，已跟踪业务文件未修改；只更新本报告，原有知识导航未跟踪文件未动。其他三个参考仓库本轮未访问或修改，其有效分析仍限定前文记录的 SHA。

### 14.9 本次 feat 核心证据索引

N 行号均对应 `5ff10250fcf011a59efe0a9a595dffc60c57f1b0`；S 行号仍对应 dev。以下本地链接打开本次工作树，不能用于覆盖前述 S 的历史行号。

| 编号 | 文件与行号 | 重点 |
|---|---|---|
| N1 | [套餐管理设计说明](/D:/Projects/Shenzhi-ResearchOS/docs/admin/plan-management-redesign.md:1) | 目标、预期、接口清单；不能直接当作完成记录 |
| N2 | [Billing 模型](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/models/billing.py:8)（8–69）；[Release 模型](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/models/agent_entitlements.py:200) | Order.sku_id、Profile、SKU、约束与 auto_rollout |
| N3 | [Catalog 初始化](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/billing/catalog.py:7)（7–96） | 默认值、test_price、两个标准月付和空表种入 |
| N4 | [Billing Service](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/billing/service.py:49)（49–177、192–206、226–435、438–598） | 报价／定价／SKU、订单恢复、付款履约、后台目录和查询 |
| N5 | [Billing Schema](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/schemas/billing.py:17)（17–57）；[Admin Billing API](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/api/admin_console.py:92)（92–117） | 请求边界、目录写入及只读订单筛选 |
| N6 | [权益 Admin Service](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/agent_entitlements/admin.py:56)（56–150、153–342、345–399） | 共享计数、版本统计、构建／预览／发布与审批路径差异 |
| N7 | [Policy 构建](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/agent_entitlements/plans.py:45)（45–146）；[规则模型](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/agent_entitlements/policy.py:12)（12–65）；[可视化发布 Schema](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/schemas/admin_plans.py:20) | 模型／Skill 权限、月窗口与可选审批字段 |
| N8 | [统一权益 API](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/api/entitlements.py:19)（19–99） | GET 中 reconcile、当前 Profile 与当前 Owner Policy 分别读取 |
| N9 | [共享分配](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/agent_entitlements/assignment.py:15)（15–43）；[实际授权](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/agent_entitlements/service.py:62) | Grant 保护、当前有效性、多规则窗口额度 |
| N10 | [生命周期](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/services/agent_entitlements/lifecycle.py:29)（29–112） | 惰性 rollout、保留期限／来源、到期回落与审计 |
| N11 | [Web Billing Client](/D:/Projects/Shenzhi-ResearchOS/apps/web/clients/backend/billing.ts:3)（3–55）；[统一 Hook](/D:/Projects/Shenzhi-ResearchOS/apps/web/clients/backend/entitlements.ts:43)；[结账弹窗](/D:/Projects/Shenzhi-ResearchOS/apps/web/features/settings/components/subscription/checkout-dialog.tsx:37)（37–70、109–118）；[订阅页](/D:/Projects/Shenzhi-ResearchOS/apps/web/features/settings/components/subscription/subscription-panel.tsx:63)（63–91、129–187）；[用量页](/D:/Projects/Shenzhi-ResearchOS/apps/web/features/settings/components/subscription/usage-panel.tsx:10)（10–41） | SKU、价格确认、旧单优先、并存读口与多配额展示 |
| N12 | [Admin PlansPage](/D:/Projects/Shenzhi-ResearchOS/apps/admin/src/features/PlansPage.tsx:9)；[商品配置](/D:/Projects/Shenzhi-ResearchOS/apps/admin/src/features/BillingCatalogPanel.tsx:24)；[订单查询](/D:/Projects/Shenzhi-ResearchOS/apps/admin/src/features/BillingOrdersPanel.tsx:5)；[可视化编辑器](/D:/Projects/Shenzhi-ResearchOS/apps/admin/src/features/PlanVisualEditor.tsx:144) | 新增后台子视图、旧 JSON 入口仍保留 |
| N13 | [Agent 能力导出](/D:/Projects/Shenzhi-ResearchOS/apps/agent/src/agent_app/management_catalog.py:268)；[内部路由](/D:/Projects/Shenzhi-ResearchOS/apps/agent/src/agent_app/api/management.py:122)；[Backend Client](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/integrations/agent_management.py:1) | 真实模型／工具／Skill 目录与能力版本 |
| N14 | [032 套餐与 SKU 迁移](/D:/Projects/Shenzhi-ResearchOS/apps/backend/migrations/versions/032_plan_management_and_skus.py:8)；[038 合并迁移](/D:/Projects/Shenzhi-ResearchOS/apps/backend/migrations/versions/038_merge_plan_management.py:3) | 新表、兼容空 sku_id、初始数据及迁移图合并 |
| N15 | [新套餐测试](/D:/Projects/Shenzhi-ResearchOS/apps/backend/tests/test_plan_management_redesign.py:58)（58–127、131–324） | FakeDb、发布／rollout／配额和目录约束；本轮未运行 |
| N16 | [Provider 契约](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/integrations/payment/base.py:9)；[回调入口](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/api/payment_webhooks.py:12)；[用户 Billing API](/D:/Projects/Shenzhi-ResearchOS/apps/backend/app/api/billing.py:8) | 与 dev 的零差异证据：同时对上述文件、integrations/payment/、apps/payment/ 做 git diff，结果为空；docs/billing/README.md 亦未变更 |

本节最终口径：**商品管理已从 dev 固定配置发展为 DB SKU＋独立 Policy 发布，支付与权益主权仍在深知；渠道接口无需因 SKU 多周期而重做，但订单价格确认、旧单恢复、Policy 追平和 Feature 变更边界需先逐项讨论。Abyter 最终接入方案继续待定。**
