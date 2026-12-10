package cn.shenzhi.payment;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import static cn.shenzhi.payment.Contracts.*;

record Settings(Map<String, String> values) {
    String get(String key) { return values.getOrDefault(key, ""); }
    String required(String key) { var value = get(key); check(!value.isBlank(), "CONFIGURATION_MISSING", 503); return value; }
    boolean enabled(String channel) { return "true".equals(get(channel.toUpperCase() + "_ENABLED")); }
    String key(String name) throws Exception { return Files.readString(Path.of(required(name))).trim(); }
    String notifyUrl(String channel) {
        String value = required(channel + "_NOTIFY_URL");
        var uri = java.net.URI.create(value);
        check("https".equals(uri.getScheme()) && uri.getHost() != null && uri.getUserInfo() == null
                && uri.getPath().equals("/api/payment-notifications/" + channel.toLowerCase()), "INVALID_NOTIFY_URL", 503);
        return value;
    }
    // Alipay expects base64 key material; both PEM and historical bare base64 are accepted.
    String alipayKey(String name) throws Exception {
        return key(name).replaceAll("-----[^-]+-----", "").replaceAll("\\s", "");
    }
}
