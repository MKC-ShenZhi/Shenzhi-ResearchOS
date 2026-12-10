package cn.shenzhi.payment;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.io.TempDir;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;
import java.net.*;
import java.net.http.*;
import javax.crypto.*;
import javax.crypto.spec.*;
import com.google.gson.*;
import com.alipay.api.internal.util.AlipaySignature;
import static org.junit.jupiter.api.Assertions.*;
import static cn.shenzhi.payment.Contracts.*;

class GatewayTest {
    @TempDir Path directory;
    KeyPair pair;
    Settings settings;
    static final String ID = "0123456789abcdef0123456789abcdef";
    static final String API_KEY = "0123456789abcdef0123456789abcdef";
    @BeforeEach void setup() throws Exception {
        var generator = KeyPairGenerator.getInstance("RSA"); generator.initialize(2048); pair = generator.generateKeyPair();
        Path privateFile = directory.resolve("private.pem"), publicFile = directory.resolve("public.pem");
        Files.writeString(privateFile, pem("PRIVATE KEY", pair.getPrivate().getEncoded()));
        Files.writeString(publicFile, pem("PUBLIC KEY", pair.getPublic().getEncoded()));
        Map<String,String> values = new HashMap<>();
        values.put("ALIPAY_APP_ID", "test-app");
        values.put("ALIPAY_PRIVATE_KEY_FILE", privateFile.toString()); values.put("ALIPAY_PUBLIC_KEY_FILE", publicFile.toString());
        values.put("ALIPAY_NOTIFY_URL", "https://web.example.test/api/payment-notifications/alipay"); values.put("ALIPAY_SANDBOX", "true");
        values.put("WECHAT_APP_ID", "test-app"); values.put("WECHAT_MCH_ID", "test-merchant");
        values.put("WECHAT_PRIVATE_KEY_FILE", privateFile.toString()); values.put("WECHAT_CERT_SERIAL", "test-serial");
        values.put("WECHAT_PUBLIC_KEY_FILE", publicFile.toString()); values.put("WECHAT_PUBLIC_KEY_ID", "PUB_KEY_ID_TEST");
        values.put("WECHAT_API_V3_KEY", API_KEY); values.put("WECHAT_NOTIFY_URL", "https://web.example.test/api/payment-notifications/wechat");
        settings = new Settings(values);
    }
    static String pem(String type, byte[] bytes) { return "-----BEGIN " + type + "-----\n" + Base64.getMimeEncoder(64, new byte[]{10}).encodeToString(bytes) + "\n-----END " + type + "-----\n"; }
    String alipayBody(Map<String,String> changes) throws Exception {
        Map<String,String> fields = new TreeMap<>(Map.of("app_id", "test-app", "seller_id", "test-merchant", "out_trade_no", ID, "trade_no", "test-transaction", "total_amount", "1.23", "trade_status", "TRADE_SUCCESS"));
        fields.putAll(changes);
        String content = fields.entrySet().stream().map(e -> e.getKey() + "=" + e.getValue()).collect(java.util.stream.Collectors.joining("&"));
        fields.put("sign", AlipaySignature.rsaSign(content, Base64.getEncoder().encodeToString(pair.getPrivate().getEncoded()), "UTF-8", "RSA2")); fields.put("sign_type", "RSA2");
        return fields.entrySet().stream().map(e -> URLEncoder.encode(e.getKey(), StandardCharsets.UTF_8) + "=" + URLEncoder.encode(e.getValue(), StandardCharsets.UTF_8)).collect(java.util.stream.Collectors.joining("&"));
    }
    @Test void alipaySignaturesFactsAndTampering() throws Exception {
        var gateway = new AlipayGateway(settings);
        var fact = gateway.verify(alipayBody(Map.of()), Map.of());
        assertEquals(ID, fact.order_id()); assertEquals(123, fact.amount()); assertEquals("paid", fact.status());
        assertThrows(Exception.class, () -> gateway.verify(alipayBody(Map.of()).replace("1.23", "1.24"), Map.of()));
        assertThrows(Exception.class, () -> gateway.verify(alipayBody(Map.of()) + "&total_amount=0.01", Map.of()));
        for (var update : List.of(Map.of("app_id", "other"), Map.of("trade_status", "REFUND"), Map.of("total_amount", "0.001"), Map.of("trans_currency", "USD")))
            assertThrows(Exception.class, () -> gateway.verify(alipayBody(update), Map.of()));
        assertEquals("pending", gateway.verify(alipayBody(Map.of("trade_status", "WAIT_BUYER_PAY")), Map.of()).status());
        assertEquals("closed", gateway.verify(alipayBody(Map.of("trade_status", "TRADE_CLOSED")), Map.of()).status());
        Files.writeString(Path.of(settings.get("ALIPAY_PRIVATE_KEY_FILE")), "invalid-key");
        assertThrows(Exception.class, () -> new AlipayGateway(settings));
    }
    record Notification(String body, Map<String,String> headers) {}
    Notification wechatBody(Map<String,Object> changes) throws Exception {
        return wechatBody(changes, java.time.Instant.now().getEpochSecond());
    }
    Notification wechatBody(Map<String,Object> changes, long timestampSeconds) throws Exception {
        Map<String,Object> value = new HashMap<>(Map.of("appid", "test-app", "mchid", "test-merchant", "out_trade_no", ID, "transaction_id", "test-transaction", "trade_state", "SUCCESS", "amount", Map.of("total", 123, "currency", "CNY")));
        value.putAll(changes);
        String nonce = "0123456789ab", associated = "transaction";
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(API_KEY.getBytes(StandardCharsets.UTF_8), "AES"), new GCMParameterSpec(128, nonce.getBytes(StandardCharsets.UTF_8)));
        cipher.updateAAD(associated.getBytes(StandardCharsets.UTF_8));
        String ciphertext = Base64.getEncoder().encodeToString(cipher.doFinal(new Gson().toJson(value).getBytes(StandardCharsets.UTF_8)));
        String body = new Gson().toJson(Map.of("id", "test-event", "event_type", "TRANSACTION.SUCCESS", "resource_type", "encrypt-resource", "resource", Map.of("algorithm", "AEAD_AES_256_GCM", "nonce", nonce, "associated_data", associated, "ciphertext", ciphertext)));
        String timestamp = Long.toString(timestampSeconds);
        var signer = Signature.getInstance("SHA256withRSA"); signer.initSign(pair.getPrivate());
        signer.update((timestamp + "\n" + nonce + "\n" + body + "\n").getBytes(StandardCharsets.UTF_8));
        return new Notification(body, Map.of("wechatpay-serial", "PUB_KEY_ID_TEST", "wechatpay-timestamp", timestamp, "wechatpay-nonce", nonce, "wechatpay-signature", Base64.getEncoder().encodeToString(signer.sign())));
    }
    @Test void wechatSignatureDecryptionAndIdentity() throws Exception {
        var gateway = new WechatGateway(settings);
        var notification = wechatBody(Map.of());
        var fact = gateway.verify(notification.body, notification.headers);
        assertEquals(123, fact.amount()); assertEquals(ID, fact.order_id()); assertEquals("paid", fact.status());
        assertThrows(Exception.class, () -> gateway.verify(notification.body + " ", notification.headers));
        for (var update : List.of(Map.<String,Object>of("mchid", "other"), Map.<String,Object>of("appid", "other"), Map.<String,Object>of("trade_state", "NOTPAY"), Map.<String,Object>of("trade_state", "PAYERROR"), Map.<String,Object>of("amount", Map.of("total", 123, "currency", "USD")))) {
            var invalid = wechatBody(update);
            assertThrows(Exception.class, () -> gateway.verify(invalid.body, invalid.headers));
        }
        var wrongKey = new HashMap<>(settings.values()); wrongKey.put("WECHAT_API_V3_KEY", "f".repeat(32));
        assertThrows(Exception.class, () -> new WechatGateway(new Settings(wrongKey)).verify(notification.body, notification.headers));
    }
    @Test void amountsAndOrderValidation() {
        assertEquals(1990, fen("19.90"));
        for (String bad : List.of("0.001", "NaN", "Infinity", "-1", "0")) assertThrows(Exception.class, () -> fen(bad));
        assertThrows(Exception.class, () -> new Order(ID, 0, "CNY", "test"));
        assertThrows(Exception.class, () -> new Order(ID, 123, "USD", "test"));
    }
    @Test void alipayInitializationPreservesCertificatePolicyAndRequiresExplicitEnvironment() throws Exception {
        String policy = java.security.Security.getProperty("jdk.certpath.disabledAlgorithms");
        assertFalse(policy.isBlank());
        new AlipayGateway(settings);
        assertEquals(policy, java.security.Security.getProperty("jdk.certpath.disabledAlgorithms"));
        for (String value : List.of("", "TRUE", "sandbox")) {
            var invalid = new HashMap<>(settings.values()); invalid.put("ALIPAY_SANDBOX", value);
            assertThrows(Exception.class, () -> new AlipayGateway(new Settings(invalid)));
        }
    }
    public static class PolicyProbe {
        public static void main(String[] args) throws Exception {
            String policy = Security.getProperty("jdk.certpath.disabledAlgorithms");
            if (policy == null || policy.isBlank()) throw new AssertionError("Missing initial policy");
            new AlipayGateway(new Settings(System.getenv()));
            if (!policy.equals(Security.getProperty("jdk.certpath.disabledAlgorithms")))
                throw new AssertionError("Certificate policy changed");
        }
    }
    @Test void certificatePolicySurvivesFirstSdkInitializationInFreshJvm() throws Exception {
        var process = new ProcessBuilder(Path.of(System.getProperty("java.home"), "bin", "java").toString(),
                "-cp", System.getProperty("surefire.test.class.path", System.getProperty("java.class.path")),
                PolicyProbe.class.getName());
        process.environment().putAll(settings.values());
        var child = process.redirectErrorStream(true).start();
        try {
            assertTrue(child.waitFor(20, java.util.concurrent.TimeUnit.SECONDS));
            assertEquals(0, child.exitValue(), new String(child.getInputStream().readAllBytes(), StandardCharsets.UTF_8));
        } finally { child.destroyForcibly(); }
    }
    @Test void wechatRejectsAuthenticExpiredFutureAndWrongSerialNotifications() throws Exception {
        var gateway = new WechatGateway(settings);
        long now = java.time.Instant.now().getEpochSecond();
        for (long timestamp : List.of(now - 600, now + 600)) {
            var message = wechatBody(Map.of(), timestamp);
            assertEquals("PAYMENT_NOTIFICATION_EXPIRED", assertThrows(Failure.class,
                    () -> gateway.verify(message.body, message.headers)).getMessage());
        }
        var valid = wechatBody(Map.of());
        var headers = new HashMap<>(valid.headers); headers.put("wechatpay-serial", "PUB_KEY_ID_OTHER");
        assertThrows(Exception.class, () -> gateway.verify(valid.body, headers));
        for (Number amount : List.<Number>of(123.9, new java.math.BigInteger("4294967419"))) {
            var message = wechatBody(Map.of("amount", Map.of("total", amount, "currency", "CNY")));
            assertThrows(Exception.class, () -> gateway.verify(message.body, message.headers));
        }
    }
    @Test void alipayPrecreateUsesExactFenAndQueryDoesNotInventIdentity() throws Exception {
        var client = (com.alipay.api.AlipayClient) java.lang.reflect.Proxy.newProxyInstance(getClass().getClassLoader(),
                new Class<?>[]{com.alipay.api.AlipayClient.class}, (proxy, method, args) -> {
                    if (args[0] instanceof com.alipay.api.request.AlipayTradePrecreateRequest request) {
                        var model = (com.alipay.api.domain.AlipayTradePrecreateModel) request.getBizModel();
                        assertEquals("1.23", model.getTotalAmount()); assertNull(model.getSellerId());
                        assertEquals(ID, model.getOutTradeNo());
                        assertEquals(settings.get("ALIPAY_NOTIFY_URL"), request.getNotifyUrl());
                        var response = new com.alipay.api.response.AlipayTradePrecreateResponse();
                        response.setCode("10000"); response.setOutTradeNo(model.getOutTradeNo()); response.setQrCode("test://qr");
                        return response;
                    }
                    var response = new com.alipay.api.response.AlipayTradeQueryResponse();
                    response.setCode("10000"); response.setTradeStatus("TRADE_SUCCESS"); response.setTotalAmount("1.23");
                    return response;
                });
        var gateway = new AlipayGateway(settings, client);
        assertEquals("test://qr", gateway.create(new Order(ID, 123, "CNY", "test")));
        var error = assertThrows(Failure.class, () -> gateway.query(ID));
        assertEquals("PAYMENT_QUERY_IDENTITY_UNVERIFIED", error.getMessage());
    }
    @Test void productionAlipayUsesAppRelationshipAndRecordsActualSeller() throws Exception {
        var values = new HashMap<>(settings.values()); values.put("ENVIRONMENT", "production");
        var sdk = (com.alipay.api.AlipayClient) java.lang.reflect.Proxy.newProxyInstance(getClass().getClassLoader(),
            new Class<?>[]{com.alipay.api.AlipayClient.class}, (proxy, method, args) -> {
                var request = (com.alipay.api.request.AlipayTradePrecreateRequest) args[0];
                var model = (com.alipay.api.domain.AlipayTradePrecreateModel) request.getBizModel();
                assertNull(model.getSellerId()); assertEquals(ID, model.getOutTradeNo()); assertEquals("19.90", model.getTotalAmount());
                var response = new com.alipay.api.response.AlipayTradePrecreateResponse();
                response.setCode("10000"); response.setOutTradeNo(ID); response.setQrCode("test://qr"); return response;
            });
        var gateway = new AlipayGateway(new Settings(values), sdk);
        assertEquals("test://qr", gateway.create(new Order(ID, 1990, "CNY", "test")));
        assertEquals("actual-seller", gateway.verify(alipayBody(Map.of("seller_id", "actual-seller")), Map.of()).merchant_id());
        assertThrows(Exception.class, () -> gateway.verify(alipayBody(Map.of("app_id", "wrong")), Map.of()));
        assertThrows(Exception.class, () -> gateway.verify(alipayBody(Map.of()).replace("1.23", "1.24"), Map.of()));
    }
    @Test void internalHttpAuthenticationAndRawNotifications() throws Exception {
        var gateway = new Gateway() {
            public void checkIdentity(String appId, String merchantId) { assertEquals("app", appId); assertEquals("merchant", merchantId); }
            public String create(Order order) { assertEquals(123, order.amount()); return "test://qr"; }
            public Fact query(String id) { return null; }
            public Fact verify(String body, Map<String,String> headers) { assertEquals("signed=raw+bytes%20", body); return new Fact(ID, "tx", 123, "CNY", "merchant", "app", "paid"); }
        };
        var server = Main.server(new InetSocketAddress("127.0.0.1", 0), "test-token", Map.of("alipay", gateway)); server.start();
        try {
            String origin = "http://127.0.0.1:" + server.getAddress().getPort();
            var client = HttpClient.newHttpClient();
            assertEquals(200, client.send(HttpRequest.newBuilder(URI.create(origin + "/health")).build(), HttpResponse.BodyHandlers.ofString()).statusCode());
            assertEquals(401, client.send(HttpRequest.newBuilder(URI.create(origin + "/internal/alipay/orders/" + ID)).build(), HttpResponse.BodyHandlers.ofString()).statusCode());
            var request = HttpRequest.newBuilder(URI.create(origin + "/internal/alipay/verify-notification")).header("Authorization", "Bearer test-token").POST(HttpRequest.BodyPublishers.ofString("signed=raw+bytes%20")).build();
            assertEquals(200, client.send(request, HttpResponse.BodyHandlers.ofString()).statusCode());
            var payload = new Gson().toJsonTree(new Order(ID, 123, "CNY", "test")).getAsJsonObject();
            payload.addProperty("app_id", "app"); payload.addProperty("merchant_id", "merchant");
            var create = HttpRequest.newBuilder(URI.create(origin + "/internal/alipay/orders")).header("Authorization", "Bearer test-token").POST(HttpRequest.BodyPublishers.ofString(payload.toString())).build();
            var response = client.send(create, HttpResponse.BodyHandlers.ofString()); assertEquals(200, response.statusCode()); assertTrue(response.body().contains("code_url"));
            payload.addProperty("amount", 1.23);
            var invalid = HttpRequest.newBuilder(create.uri()).header("Authorization", "Bearer test-token").POST(HttpRequest.BodyPublishers.ofString(payload.toString())).build();
            assertEquals(400, client.send(invalid, HttpResponse.BodyHandlers.ofString()).statusCode());
            payload.addProperty("amount", new java.math.BigInteger("18446744073709551739"));
            var overflow = HttpRequest.newBuilder(create.uri()).header("Authorization", "Bearer test-token").POST(HttpRequest.BodyPublishers.ofString(payload.toString())).build();
            assertEquals(400, client.send(overflow, HttpResponse.BodyHandlers.ofString()).statusCode());
            var disabled = HttpRequest.newBuilder(URI.create(origin + "/internal/wechat/orders/" + ID)).header("Authorization", "Bearer test-token").build();
            assertEquals(503, client.send(disabled, HttpResponse.BodyHandlers.ofString()).statusCode());
        } finally { server.stop(0); }
    }
    @Test void wechatNativeSdkRequestAndStrictQueryStates() throws Exception {
        var state = new java.util.concurrent.atomic.AtomicReference<>("SUCCESS");
        var httpClient = new com.wechat.pay.java.core.http.HttpClient() {
            public <T> com.wechat.pay.java.core.http.HttpResponse<T> execute(com.wechat.pay.java.core.http.HttpRequest request, Class<T> type) {
                String body;
                if (request.getHttpMethod() == com.wechat.pay.java.core.http.HttpMethod.POST) {
                    var payload = JsonParser.parseString(((com.wechat.pay.java.core.http.JsonRequestBody) request.getBody()).getBody()).getAsJsonObject();
                    assertEquals(123, payload.getAsJsonObject("amount").get("total").getAsInt());
                    assertEquals("CNY", payload.getAsJsonObject("amount").get("currency").getAsString());
                    assertEquals("test-app", payload.get("appid").getAsString());
                    assertEquals("test-merchant", payload.get("mchid").getAsString());
                    assertEquals(ID, payload.get("out_trade_no").getAsString());
                    assertEquals(settings.get("WECHAT_NOTIFY_URL"), payload.get("notify_url").getAsString());
                    body = "{\"code_url\":\"test://wechat-qr\"}";
                } else {
                    assertTrue(request.getUrl().toString().contains("mchid=test-merchant"));
                    body = new Gson().toJson(Map.of("appid", "test-app", "mchid", "test-merchant", "out_trade_no", ID,
                            "transaction_id", "test-tx", "trade_state", state.get(), "amount", Map.of("total", 123, "currency", "CNY")));
                }
                var original = new com.wechat.pay.java.core.http.OriginalResponse.Builder().request(request).statusCode(200)
                        .contentType("application/json").headers(Map.of("Content-Type", "application/json")).body(body).build();
                return new com.wechat.pay.java.core.http.HttpResponse.Builder<T>().originalResponse(original).serviceResponseType(type).build();
            }
            public java.io.InputStream download(String url) { throw new AssertionError("No network downloads in offline tests"); }
        };
        var service = new com.wechat.pay.java.service.payments.nativepay.NativePayService.Builder().httpClient(httpClient).build();
        var gateway = new WechatGateway(settings, service);
        assertEquals("test://wechat-qr", gateway.create(new Order(ID, 123, "CNY", "test")));
        for (var expected : Map.of("SUCCESS", "paid", "NOTPAY", "pending", "USERPAYING", "pending", "CLOSED", "closed", "REVOKED", "closed").entrySet()) {
            state.set(expected.getKey()); assertEquals(expected.getValue(), gateway.query(ID).status());
        }
        for (String invalid : List.of("PAYERROR", "REFUND")) { state.set(invalid); assertThrows(Exception.class, () -> gateway.query(ID)); }
        assertThrows(Failure.class, () -> gateway.checkIdentity("other", "test-merchant"));
        new AlipayGateway(settings).checkIdentity("test-app", "other");
        assertThrows(Failure.class, () -> new AlipayGateway(settings).checkIdentity("wrong-app", "test-merchant"));
    }
}
