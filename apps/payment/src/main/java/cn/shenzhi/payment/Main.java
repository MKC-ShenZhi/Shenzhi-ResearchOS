package cn.shenzhi.payment;

import com.google.gson.*;
import com.sun.net.httpserver.*;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import static cn.shenzhi.payment.Contracts.*;

public final class Main {
    private static final Gson JSON = new GsonBuilder().serializeNulls().create();
    public static void main(String[] args) throws Exception {
        System.setProperty("sun.net.httpserver.maxReqTime", System.getProperty("sun.net.httpserver.maxReqTime", "25"));
        System.setProperty("sun.net.httpserver.maxRspTime", System.getProperty("sun.net.httpserver.maxRspTime", "25"));
        System.setProperty("jdk.httpserver.maxConnections", System.getProperty("jdk.httpserver.maxConnections", "256"));
        if (args.length == 1 && args[0].equals("healthcheck")) {
            var request = HttpRequest.newBuilder(URI.create("http://127.0.0.1:8090/health")).timeout(java.time.Duration.ofSeconds(3)).build();
            System.exit(HttpClient.newHttpClient().send(request, HttpResponse.BodyHandlers.discarding()).statusCode() == 200 ? 0 : 1);
        }
        try {
            var settings = new Settings(System.getenv());
            String token = settings.required("PAYMENT_SERVICE_TOKEN");
            Map<String, Gateway> gateways = new HashMap<>();
            if (settings.enabled("alipay")) gateways.put("alipay", new AlipayGateway(settings));
            if (settings.enabled("wechat")) gateways.put("wechat", new WechatGateway(settings));
            var server = server(new InetSocketAddress(8090), token, gateways);
            Runtime.getRuntime().addShutdownHook(new Thread(() -> server.stop(3)));
            server.start();
            System.out.println("Payment service listening on 8090");
        } catch (Exception e) {
            System.err.println("Payment startup rejected: check channel configuration and mounted credentials");
            System.exit(1);
        }
    }
    static HttpServer server(InetSocketAddress address, String token, Map<String, Gateway> gateways) throws Exception {
        check(token != null && !token.isBlank(), "INTERNAL_CREDENTIAL_REQUIRED", 503);
        var server = HttpServer.create(address, 64);
        server.setExecutor(Executors.newVirtualThreadPerTaskExecutor());
        var permits = new Semaphore(64);
        server.createContext("/", exchange -> {
            boolean acquired = false;
            boolean notification = exchange.getRequestURI().getPath().endsWith("/verify-notification");
            try {
                String path = exchange.getRequestURI().getPath(), method = exchange.getRequestMethod();
                if (path.equals("/health") && method.equals("GET")) { reply(exchange, 200, Map.of("status", "ok")); return; }
                check(MessageDigest.isEqual(("Bearer " + token).getBytes(StandardCharsets.UTF_8),
                        exchange.getRequestHeaders().getFirst("Authorization") == null ? new byte[0]
                                : exchange.getRequestHeaders().getFirst("Authorization").getBytes(StandardCharsets.UTF_8)), "UNAUTHORIZED", 401);
                acquired = permits.tryAcquire(); check(acquired, "PAYMENT_BUSY", 503);
                String[] parts = path.split("/");
                check(parts.length >= 4 && parts[1].equals("internal"), "NOT_FOUND", 404);
                check(Set.of("alipay", "wechat").contains(parts[2]), "NOT_FOUND", 404);
                Gateway gateway = gateways.get(parts[2]); check(gateway != null, "CHANNEL_DISABLED", 503);
                byte[] bytes = exchange.getRequestBody().readNBytes(1048577);
                check(bytes.length <= 1048576, "BODY_TOO_LARGE", 413);
                String body = StandardCharsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(bytes)).toString();
                Object result;
                if (parts.length == 4 && parts[3].equals("orders") && method.equals("POST")) {
                    Order order;
                    try {
                        var json = JsonParser.parseString(body).getAsJsonObject();
                        gateway.checkIdentity(json.get("app_id").getAsString(), json.get("merchant_id").getAsString());
                        check(json.get("amount").isJsonPrimitive() && json.getAsJsonPrimitive("amount").isNumber()
                                && json.get("amount").getAsBigDecimal().scale() <= 0, "INVALID_AMOUNT", 400);
                        // Gson's tree reader can truncate an overflowing integer to
                        // long. Normalize only after an exact, range-checked conversion.
                        json.addProperty("amount", json.get("amount").getAsBigDecimal().longValueExact());
                        order = JSON.fromJson(json, Order.class);
                    } catch (Failure e) { throw e; }
                    catch (Exception e) { throw new Failure("INVALID_ORDER", 400); }
                    result = Map.of("kind", "qr", "code_url", gateway.create(order));
                } else if (parts.length == 5 && parts[3].equals("orders") && method.equals("GET")) {
                    check(parts[4].matches("[a-f0-9]{32}"), "INVALID_ORDER_ID", 400);
                    result = gateway.query(parts[4]);
                } else if (parts.length == 4 && parts[3].equals("verify-notification") && method.equals("POST")) {
                    Map<String, String> headers = new HashMap<>();
                    exchange.getRequestHeaders().forEach((key, values) -> {
                        check(values.size() == 1, "INVALID_HEADERS", 400);
                        headers.put(key.toLowerCase(Locale.ROOT), values.getFirst());
                    });
                    result = gateway.verify(body, headers);
                } else throw new Failure("NOT_FOUND", 404);
                reply(exchange, 200, result);
            } catch (Failure e) { reply(exchange, e.status, Map.of("error", e.getMessage())); }
            catch (Exception e) { reply(exchange, notification ? 400 : 502, Map.of("error", notification ? "PAYMENT_NOTIFICATION_REJECTED" : "PAYMENT_CHANNEL_FAILED")); }
            finally { if (acquired) permits.release(); exchange.close(); }
        });
        return server;
    }
    private static void reply(HttpExchange exchange, int status, Object value) throws java.io.IOException {
        byte[] bytes = JSON.toJson(value).getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        exchange.sendResponseHeaders(status, bytes.length); exchange.getResponseBody().write(bytes);
    }
}
