package cn.shenzhi.payment;

import com.alipay.api.*;
import com.alipay.api.domain.*;
import com.alipay.api.request.*;
import com.alipay.api.internal.util.AlipaySignature;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.*;
import static cn.shenzhi.payment.Contracts.*;

final class AlipayGateway implements Gateway {
    private final AlipayClient client;
    private final String appId, publicKey, notifyUrl;
    AlipayGateway(Settings settings) throws Exception {
        this(settings, null);
    }
    AlipayGateway(Settings settings, AlipayClient testClient) throws Exception {
        appId = settings.required("ALIPAY_APP_ID");
        publicKey = settings.alipayKey("ALIPAY_PUBLIC_KEY_FILE"); notifyUrl = settings.notifyUrl("ALIPAY");
        String privateKey = settings.alipayKey("ALIPAY_PRIVATE_KEY_FILE");
        var factory = java.security.KeyFactory.getInstance("RSA");
        var privateRsa = (java.security.interfaces.RSAPrivateKey) factory.generatePrivate(
                new java.security.spec.PKCS8EncodedKeySpec(Base64.getDecoder().decode(privateKey)));
        var publicRsa = (java.security.interfaces.RSAPublicKey) factory.generatePublic(
                new java.security.spec.X509EncodedKeySpec(Base64.getDecoder().decode(publicKey)));
        check(privateRsa.getModulus().bitLength() >= 2048 && publicRsa.getModulus().bitLength() >= 2048,
                "INVALID_RSA_KEY", 503);
        var config = new AlipayConfig();
        String sandbox = settings.required("ALIPAY_SANDBOX");
        check(Set.of("true", "false").contains(sandbox), "INVALID_ALIPAY_ENVIRONMENT", 503);
        config.setServerUrl("true".equals(sandbox)
                ? "https://openapi-sandbox.dl.alipaydev.com/gateway.do" : "https://openapi.alipay.com/gateway.do");
        config.setAppId(appId); config.setPrivateKey(privateKey);
        config.setAlipayPublicKey(publicKey); config.setSignType("RSA2"); config.setCharset("UTF-8");
        config.setFormat("json"); config.setConnectTimeout(5000); config.setReadTimeout(15000);
        // SDK diagnostic logging can contain signed requests; never enable it here.
        com.alipay.api.internal.util.AlipayLogger.setNeedEnableLogger(false);
        client = testClient == null ? secureClient(config) : testClient;
    }
    private static synchronized AlipayClient secureClient(AlipayConfig config) throws Exception {
        // SDK 4.40.272.ALL clears this JVM policy in AbstractAlipayClient's
        // static initializer. Restore it BEFORE constructing any HTTP/TLS client.
        String policy = java.security.Security.getProperty("jdk.certpath.disabledAlgorithms");
        check(policy != null && !policy.isBlank(), "CERTIFICATE_POLICY_REQUIRED", 503);
        try {
            Class.forName("com.alipay.api.AbstractAlipayClient", true, AlipayGateway.class.getClassLoader());
        } finally {
            java.security.Security.setProperty("jdk.certpath.disabledAlgorithms", policy);
        }
        return new DefaultAlipayClient(config);
    }
    public String create(Order order) throws Exception {
        var model = new AlipayTradePrecreateModel();
        model.setOutTradeNo(order.order_id()); model.setSubject(order.description());
        model.setTotalAmount(java.math.BigDecimal.valueOf(order.amount(), 2).toPlainString());
        model.setQrCodeTimeoutExpress("10m");
        var request = new AlipayTradePrecreateRequest(); request.setBizModel(model); request.setNotifyUrl(notifyUrl);
        var response = client.execute(request);
        check(response.isSuccess(), "PAYMENT_ENTRY_UNAVAILABLE", 409);
        check(response.getQrCode() != null && order.order_id().equals(response.getOutTradeNo()), "ALIPAY_CREATE_FAILED", 502);
        return response.getQrCode();
    }
    public void checkIdentity(String app, String merchant) {
        check(appId.equals(app), "PAYMENT_MERCHANT_CHANGED", 409);
    }
    public Fact query(String id) throws Exception {
        var model = new AlipayTradeQueryModel(); model.setOutTradeNo(id);
        var request = new AlipayTradeQueryRequest(); request.setBizModel(model);
        var response = client.execute(request); // Official SDK verifies response signature.
        if ("ACQ.TRADE_NOT_EXIST".equals(response.getSubCode())) return null;
        check(response.isSuccess(), "ALIPAY_QUERY_FAILED", 502);
        // TradeQuery does not attest app_id. Local configuration
        // cannot substitute for channel identity; only signed notifications can settle.
        throw new Failure("PAYMENT_QUERY_IDENTITY_UNVERIFIED", 409);
    }
    public Fact verify(String body, Map<String, String> headers) throws Exception {
        Map<String, String> fields = new TreeMap<>();
        for (String part : body.split("&", -1)) {
            String[] pair = part.split("=", 2);
            check(pair.length == 2, "PAYMENT_SIGNATURE_INVALID", 400);
            String key = URLDecoder.decode(pair[0], StandardCharsets.UTF_8);
            String value = URLDecoder.decode(pair[1], StandardCharsets.UTF_8);
            check(fields.putIfAbsent(key, value) == null, "PAYMENT_SIGNATURE_INVALID", 400);
        }
        check("RSA2".equals(fields.get("sign_type")) && fields.containsKey("sign")
                && AlipaySignature.rsaCheckV1(fields, publicKey, "UTF-8", "RSA2"), "PAYMENT_SIGNATURE_INVALID", 400);
        check(appId.equals(fields.get("app_id")), "PAYMENT_MERCHANT_MISMATCH", 400);
        String currency = fields.getOrDefault("trans_currency", "CNY");
        String state = switch (fields.getOrDefault("trade_status", "")) {
            case "TRADE_SUCCESS", "TRADE_FINISHED" -> "paid";
            case "WAIT_BUYER_PAY" -> "pending";
            case "TRADE_CLOSED" -> "closed";
            default -> throw new Failure("PAYMENT_STATE_INVALID", 400);
        };
        return new Fact(fields.get("out_trade_no"), fields.getOrDefault("trade_no", ""),
                fen(fields.get("total_amount")), currency, fields.get("seller_id"), fields.get("app_id"), state);
    }
}
