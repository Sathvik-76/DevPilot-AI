# Classes that work with other classes. Good tests put stand-ins (mocks) in the place of those.
from evals.cases import Case

MOCK_CASES = [
    Case(
        name="ignored_payment",
        code="""
interface PaymentGateway {
    /** False when the bank refuses the payment. */
    boolean charge(String customer, int cents);
}

public class Checkout {
    private final PaymentGateway gateway;

    public Checkout(PaymentGateway gateway) {
        this.gateway = gateway;
    }

    /** Charges the customer once. Returns "paid", or "refused" when the bank refuses the payment. */
    public String pay(String customer, int cents) {
        gateway.charge(customer, cents);
        return "paid";
    }
}
""",
        bug='gateway.charge(customer, cents);\n        return "paid";',
        fix='return gateway.charge(customer, cents) ? "paid" : "refused";',
        proof='assertEquals("refused", new Checkout((customer, cents) -> false).pay("ann", 100));',
    ),
    Case(
        name="half_a_transfer",
        code="""
interface Accounts {
    int balance(String account);
    void save(String account, int balance);
}

public class Transfer {
    private final Accounts accounts;

    public Transfer(Accounts accounts) {
        this.accounts = accounts;
    }

    /** Moves money between two different accounts and saves both. Saves nothing when the first has too little. */
    public boolean move(String from, String to, int amount) {
        int left = accounts.balance(from) - amount;
        accounts.save(from, left);
        if (left < 0) {
            return false;
        }
        accounts.save(to, accounts.balance(to) + amount);
        return true;
    }
}
""",
        bug="""        accounts.save(from, left);
        if (left < 0) {
            return false;
        }
""",
        fix="""        if (left < 0) {
            return false;
        }
        accounts.save(from, left);
""",
        proof="""
var saved = new java.util.ArrayList<String>();
var accounts = new Accounts() {
    public int balance(String account) { return 10; }
    public void save(String account, int balance) { saved.add(account); }
};
assertFalse(new Transfer(accounts).move("a", "b", 50));
assertTrue(saved.isEmpty());
""",
    ),
    Case(
        name="unwanted_mail",
        code="""
interface Customers {
    boolean wantsMail(String customer);
}

interface Mailer {
    void send(String customer, String text);
}

public class Newsletter {
    private final Customers customers;
    private final Mailer mailer;

    public Newsletter(Customers customers, Mailer mailer) {
        this.customers = customers;
        this.mailer = mailer;
    }

    /** Sends the text to every customer who wants mail. Returns how many mails were sent. */
    public int send(java.util.List<String> names, String text) {
        int sent = 0;
        for (String name : names) {
            mailer.send(name, text);
            if (customers.wantsMail(name)) sent++;
        }
        return sent;
    }
}
""",
        bug="""            mailer.send(name, text);
            if (customers.wantsMail(name)) sent++;
""",
        fix="""            if (customers.wantsMail(name)) {
                mailer.send(name, text);
                sent++;
            }
""",
        proof="""
var mails = new java.util.ArrayList<String>();
new Newsletter(name -> name.equals("ann"), (name, text) -> mails.add(name)).send(java.util.List.of("ann", "bob"), "hi");
assertEquals(java.util.List.of("ann"), mails);
""",
    ),
]
