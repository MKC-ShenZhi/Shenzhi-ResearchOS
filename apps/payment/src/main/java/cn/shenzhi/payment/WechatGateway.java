package cn.shenzhi.payment;

import com.wechat.pay.java.core.*;
import com.wechat.pay.java.core.http.DefaultHttpClientBuilder;
import com.wechat.pay.java.core.notification.*;
import com.wechat.pay.java.core.exception.ServiceException;
import com.wechat.pay.java.service.payments.nativepay.NativePayService;
import com.wechat.pay.java.service.payments.nativepay.model.*;
import com.wechat.pay.java.service.payments.model.Transaction;
import java.util.Map;
import static cn.shenzhi.payment.Contracts.*;

final class WechatGateway implements Gateway {
    private final NativePayService service;
    private final NotificationParser parser;
    private final String appId, merchantId, notifyUrl;
    WechatGateway(Settings settings) {
        this(settings, null);
    }
    WechatGateway(Settings settings, NativePayService testService) {
        appId = settings.required("WECHAT_APP_ID"); merchantId = settings.required("WECHAT_MCH_ID");
        notifyUrl = settings.notifyUrl("WECHAT");
        check(settings.required("WECHAT_API_V3_KEY").getBytes(java.nio.charset.StandardCharsets.UTF_8).length == 32, "INVALID_API_KEY", 503);
        Config config;
        if (!settings.get("WECHAT_PUBLIC_KEY_ID").isBlank()) {
            config = new RSAPublicKeyConfig.Builder().merchantId(merchantId)
                    .privateKeyFromPath(settings.required("WECHAT_PRIVATE_KEY_FILE"))
                    .merchantSerialNumber(settings.required("WECHAT_CERT_SERIAL"))
                    .publicKeyFromPath(settings.required("WECHAT_PUBLIC_KEY_FILE"))
                    .publicKeyId(settings.required("WECHAT_PUBLIC_KEY_ID"))
                    .apiV3Key(settings.required("WECHAT_API_V3_KEY")).build();
        } else {
            config = new RSAAutoCertificateConfig.Builder().merchantId(merchantId)
                    .privateKeyFromPath(settings.required("WECHAT_PRIVATE_KEY_FILE"))
                    .merchantSerialNumber(settings.required("WECHAT_CERT_SERIAL"))
                    .apiV3Key(settings.required("WECHAT_API_V3_KEY")).build();
        }
        service = testService == null ? new NativePayService.Builder().httpClient(new DefaultHttpClientBuilder().config(config)
                .connectTimeoutMs(5000).readTimeoutMs(15000).writeTimeoutMs(15000).build()).build() : testService;
        parser = new NotificationParser((NotificationConfig) config);
    }
    public String create(Order order) {
        var request = new PrepayRequest();
        request.setAppid(appId); request.setMchid(merchantId); request.setOutTradeNo(order.order_id());
        request.setDescription(order.description()); request.setNotifyUrl(notifyUrl);
        var amount = new Amount(); amount.setTotal(Math.toIntExact(order.amount())); amount.setCurrency(order.currency());
        request.setAmount(amount);
        com.wechat.pay.java.service.payments.nativepay.model.PrepayResponse response;
        try { response = service.prepay(request); }
        catch (ServiceException e) { throw new Failure("PAYMENT_ENTRY_UNAVAILABLE", 409); }
        check(response.getCodeUrl() != null && !response.getCodeUrl().isBlank(), "WECHAT_CREATE_FAILED", 502);
        return response.getCodeUrl();
    }
    public void checkIdentity(String app, String merchant) {
        check(appId.equals(app) && merchantId.equals(merchant), "PAYMENT_MERCHANT_CHANGED", 409);
    }
    public Fact query(String id) {
        var request = new QueryOrderByOutTradeNoRequest(); request.setMchid(merchantId);
        request.setOutTradeNo(id);
        try { return fact(service.queryOrderByOutTradeNo(request)); }
        catch (ServiceException e) {
            if ("ORDER_NOT_EXIST".equals(e.getErrorCode())) return null;
            throw e;
        }
    }
    public Fact verify(String body, Map<String, String> headers) {
        String timestamp = headers.get("wechatpay-timestamp");
        check(timestamp != null && timestamp.matches("[0-9]{1,12}")
                && Math.abs(java.time.Instant.now().getEpochSecond() - Long.parseLong(timestamp)) <= 300,
                "PAYMENT_NOTIFICATION_EXPIRED", 400);
        check(!headers.containsKey("wechatpay-signature-type") || "WECHATPAY2-SHA256-RSA2048".equals(headers.get("wechatpay-signature-type")),
                "PAYMENT_SIGNATURE_INVALID", 400);
        // Official SDK verifies the complete signed envelope before AES-GCM decryption.
        var request = new RequestParam.Builder().serialNumber(headers.get("wechatpay-serial"))
                .nonce(headers.get("wechatpay-nonce")).timestamp(headers.get("wechatpay-timestamp"))
                .signature(headers.get("wechatpay-signature")).body(body).build();
        var transaction = parser.parse(request, Transaction.class);
        var envelope = com.google.gson.JsonParser.parseString(body).getAsJsonObject();
        check("TRANSACTION.SUCCESS".equals(envelope.get("event_type").getAsString()), "PAYMENT_STATE_INVALID", 400);
        var result = fact(transaction);
        check("paid".equals(result.status()), "PAYMENT_STATE_INVALID", 400);
        return result;
    }
    Fact fact(Transaction value) {
        check(value != null && appId.equals(value.getAppid()) && merchantId.equals(value.getMchid())
                && value.getAmount() != null && value.getAmount().getTotal() != null, "PAYMENT_MERCHANT_MISMATCH", 400);
        String state = switch (value.getTradeState().name()) {
            case "SUCCESS" -> "paid";
            case "NOTPAY", "USERPAYING" -> "pending";
            case "CLOSED", "REVOKED" -> "closed";
            default -> throw new Failure("PAYMENT_STATE_INVALID", 400);
        };
        return new Fact(value.getOutTradeNo(), value.getTransactionId(), value.getAmount().getTotal(),
                value.getAmount().getCurrency(), value.getMchid(), value.getAppid(), state);
    }
}
