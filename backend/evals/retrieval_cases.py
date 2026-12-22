from dataclasses import dataclass


@dataclass
class RetrievalCase:
    name: str
    code: str        # what a user submits
    expected: set[str]  # the chunks of evals/shop that a reviewer needs to see


# "uses": the code calls the project. The names in the code point to the answer.
# "similar": the code repeats something the project already has, under other names.
CASES = [
    RetrievalCase(
        name="uses_checkout_total",
        code="""
public class Checkout {
    private final DiscountPolicy policy = new DiscountPolicy();

    public Money total(Order order) {
        Money subtotal = order.subtotal();
        return subtotal.minusPercent(policy.percentFor(order.customer(), subtotal));
    }
}
""",
        expected={"Order.subtotal", "Money.minusPercent", "DiscountPolicy.percentFor"},
    ),
    RetrievalCase(
        name="uses_find_order",
        code="""
public class OrderPage {
    private final OrderRepository repository = new OrderRepository();

    public String title(String id) {
        Order order = repository.find(id).get();
        return "Order " + id + " is " + order.status();
    }
}
""",
        expected={"OrderRepository.find", "Order.status"},
    ),
    RetrievalCase(
        name="uses_reserve",
        code="""
public class Packing {
    /** Takes every item of the order out of stock. */
    public void pack(Order order, Warehouse warehouse) {
        for (Item item : order.items()) {
            warehouse.reserve(item.sku(), item.quantity());
        }
    }
}
""",
        expected={"Warehouse.reserve", "Item"},
    ),
    RetrievalCase(
        name="uses_charge",
        code="""
public class Billing {
    private final PaymentGateway gateway;

    public Billing(PaymentGateway gateway) {
        this.gateway = gateway;
    }

    public boolean pay(Order order, String cardToken) {
        try {
            gateway.charge(cardToken, order.subtotal());
        } catch (PaymentException error) {
            return pay(order, cardToken);
        }
        order.markPaid();
        return true;
    }
}
""",
        expected={"PaymentGateway.charge", "PaymentException"},
    ),
    RetrievalCase(
        name="uses_type_never_named",
        code="""
public class Rewards {
    /** One point for each full euro spent. */
    public void reward(Order order) {
        order.customer().addPoints((int) (order.subtotal().cents() / 100));
    }
}
""",
        expected={"Customer.addPoints", "Order.subtotal"},
    ),
    RetrievalCase(
        name="similar_email_check",
        code="""
public class SignUpForm {
    static boolean looksLikeAddress(String input) {
        int at = input.indexOf('@');
        return at > 0 && input.indexOf('.', at) > at + 1;
    }
}
""",
        expected={"EmailValidator.isValid"},
    ),
    RetrievalCase(
        name="similar_retry_loop",
        code="""
public class Downloader {
    static byte[] fetch(java.net.URL url) throws Exception {
        int pause = 100;
        for (int tries = 0; tries < 5; tries++) {
            try (var in = url.openStream()) {
                return in.readAllBytes();
            } catch (java.io.IOException e) {
                Thread.sleep(pause);
                pause = pause * 2;
            }
        }
        throw new java.io.IOException("gave up");
    }
}
""",
        expected={"Retry.withBackoff"},
    ),
    RetrievalCase(
        name="similar_password_storage",
        code="""
public class Accounts {
    static String protect(String secret) throws Exception {
        var digest = java.security.MessageDigest.getInstance("MD5");
        return java.util.HexFormat.of().formatHex(digest.digest(secret.getBytes()));
    }
}
""",
        expected={"PasswordHasher.hash"},
    ),
    RetrievalCase(
        name="similar_price_text",
        code="""
public class Receipt {
    /** Shows a price such as 5.00 EUR. */
    static String show(long amountInCents) {
        return amountInCents / 100 + "." + amountInCents % 100 + " EUR";
    }
}
""",
        expected={"Money.format"},
    ),
    RetrievalCase(
        name="similar_csv_export",
        code="""
public class ReportExport {
    static String row(String... columns) {
        StringBuilder out = new StringBuilder();
        for (String column : columns) out.append(column).append(',');
        return out.toString();
    }
}
""",
        expected={"CsvWriter.line"},
    ),
]
