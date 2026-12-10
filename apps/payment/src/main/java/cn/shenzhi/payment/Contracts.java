package cn.shenzhi.payment;

import java.math.BigDecimal;
import java.util.Map;

final class Contracts {
    record Order(String order_id, long amount, String currency, String description) {
        Order {
            check(order_id != null && order_id.matches("[a-f0-9]{32}") && amount > 0 && amount <= Integer.MAX_VALUE
                    && "CNY".equals(currency) && description != null && !description.isBlank()
                    && description.getBytes(java.nio.charset.StandardCharsets.UTF_8).length <= 127, "INVALID_ORDER", 400);
        }
    }
    record Fact(String order_id, String transaction_id, long amount, String currency,
                String merchant_id, String app_id, String status) {
        Fact {
            check(order_id != null && order_id.matches("[a-f0-9]{32}") && amount > 0 && "CNY".equals(currency)
                    && merchant_id != null && !merchant_id.isBlank() && app_id != null && !app_id.isBlank()
                    && java.util.Set.of("pending", "paid", "closed").contains(status)
                    && (!"paid".equals(status) || transaction_id != null && !transaction_id.isBlank()), "INVALID_PAYMENT_FACT", 400);
        }
    }
    interface Gateway {
        void checkIdentity(String appId, String merchantId);
        String create(Order order) throws Exception;
        Fact query(String id) throws Exception;
        Fact verify(String body, Map<String, String> headers) throws Exception;
    }
    static long fen(String value) {
        try {
            long result = new BigDecimal(value).movePointRight(2).longValueExact();
            check(result > 0, "INVALID_AMOUNT", 400);
            return result;
        } catch (NumberFormatException | ArithmeticException | NullPointerException e) { throw new Failure("INVALID_AMOUNT", 400); }
    }
    static void check(boolean valid, String code, int status) { if (!valid) throw new Failure(code, status); }
    static final class Failure extends RuntimeException {
        final int status;
        Failure(String code, int status) { super(code); this.status = status; }
    }
}
