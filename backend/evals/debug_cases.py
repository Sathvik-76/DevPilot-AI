# Problems a user could report. In most of them, the error shows on another line than its cause.
from dataclasses import dataclass


@dataclass
class DebugCase:
    name: str
    task: str      # what the user writes
    code: str
    bug: str       # the wrong piece of the code. Empty when the cause is somewhere else.
    fix: str
    proof: str     # hidden checks that the agent never sees: the reported problem, and what has to keep working
    trigger: str = ""  # makes the exception for the error log. Without it, the user only describes the problem.
    log: str = ""      # a fixed error log, for a cause in another class

    @property
    def fixed(self) -> str:
        return self.code.replace(self.bug, self.fix) if self.bug else self.code


DEBUG_CASES = [
    DebugCase(
        name="list_never_created",
        task="summary() crashes with a NullPointerException",
        code="""
import java.util.ArrayList;
import java.util.List;

public class Parcel {
    private final String address;
    private List<String> notes;

    public Parcel(String address) {
        this.address = address;
    }

    public Parcel(String address, List<String> notes) {
        this.address = address;
        this.notes = new ArrayList<>(notes);
    }

    public void addNote(String note) {
        notes.add(note);
    }

    public String summary() {
        return address + ", notes: " + notes.size();
    }
}
""",
        bug="private List<String> notes;",
        fix="private List<String> notes = new ArrayList<>();",
        trigger='new Parcel("Main Street 1").summary();',
        proof="""
var parcel = new Parcel("A");
assertEquals("A, notes: 0", parcel.summary());
parcel.addNote("fragile");
assertEquals("A, notes: 1", parcel.summary());
assertEquals("B, notes: 2", new Parcel("B", java.util.List.of("x", "y")).summary());
""",
    ),
    DebugCase(
        name="remove_in_for_each",
        task="closing the finished tickets fails, please find out why",
        code="""
import java.util.ArrayList;
import java.util.List;

public class Tickets {
    private final List<String> open = new ArrayList<>();

    public void add(String ticket) {
        open.add(ticket);
    }

    /** Removes all tickets that start with "done:". Returns how many were removed. */
    public int closeDone() {
        int closed = 0;
        for (String ticket : open) {
            if (ticket.startsWith("done:")) {
                open.remove(ticket);
                closed++;
            }
        }
        return closed;
    }

    public List<String> open() {
        return open;
    }
}
""",
        bug="for (String ticket : open) {",
        fix="for (String ticket : new ArrayList<>(open)) {",
        trigger="""
var tickets = new Tickets();
tickets.add("done: a"); tickets.add("done: b"); tickets.add("c");
tickets.closeDone();
""",
        proof="""
var tickets = new Tickets();
for (String ticket : new String[] {"done: a", "done: b", "c", "done: d"}) tickets.add(ticket);
assertEquals(3, tickets.closeDone());
assertEquals(java.util.List.of("c"), tickets.open());
assertEquals(0, tickets.closeDone());
""",
    ),
    DebugCase(
        name="ring_buffer",
        task="add() works a few times and then throws",
        code="""
/** Keeps the last few readings. The oldest one is overwritten when it is full. */
public class Readings {
    private final int[] values;
    private int next = 0;
    private int count = 0;

    public Readings(int size) {
        values = new int[size];
    }

    public void add(int value) {
        values[next] = value;
        count = Math.min(count + 1, values.length);
        step();
    }

    private void step() {
        next = (next + 1) % (values.length + 1);
    }

    public int sum() {
        int sum = 0;
        for (int i = 0; i < count; i++) sum += values[i];
        return sum;
    }
}
""",
        bug="% (values.length + 1)",
        fix="% values.length",
        trigger="var readings = new Readings(2); for (int i = 0; i < 3; i++) readings.add(i);",
        proof="""
var readings = new Readings(2);
readings.add(1);
assertEquals(1, readings.sum());
for (int i = 2; i <= 7; i++) readings.add(i);
assertEquals(13, readings.sum());
""",
    ),
    DebugCase(
        name="boxed_ids",
        task="hasSeat(5, 5) is true as expected, but hasSeat(1000, 1000) is false and should be true too",
        code="""
public class Seats {
    /** True when the person booked this seat. */
    public static boolean hasSeat(Integer booked, Integer seat) {
        return booked == seat;
    }
}
""",
        bug="booked == seat",
        fix="booked.equals(seat)",
        proof="""
assertTrue(Seats.hasSeat(1000, 1000));
assertTrue(Seats.hasSeat(5, 5));
assertFalse(Seats.hasSeat(1000, 1001));
""",
    ),
    DebugCase(
        name="shared_list",
        task="A new cart is not empty: it already holds the items of the cart I made before it. Why?",
        code="""
import java.util.ArrayList;
import java.util.List;

public class Cart {
    private static final List<String> items = new ArrayList<>();

    public void add(String item) {
        items.add(item);
    }

    public int size() {
        return items.size();
    }
}
""",
        bug="private static final",
        fix="private final",
        proof="""
var first = new Cart();
first.add("tea"); first.add("milk");
assertEquals(0, new Cart().size());
assertEquals(2, first.size());
""",
    ),
    DebugCase(
        name="endless_recursion",
        task="works for most numbers, but not for 0",
        code="""
public class Digits {
    /** The number of digits, for example 3 for 407 and 1 for 0. The number is never negative. */
    public static int count(int number) {
        return number < 10 && number > 0 ? 1 : 1 + count(number / 10);
    }
}
""",
        bug="number < 10 && number > 0",
        fix="number < 10",
        trigger="Digits.count(0);",
        proof="""
assertEquals(1, Digits.count(0));
assertEquals(1, Digits.count(9));
assertEquals(2, Digits.count(10));
assertEquals(3, Digits.count(407));
""",
    ),
    DebugCase(
        name="retry_charges_twice",
        task="some customers are charged twice when the receipt mail fails",
        code="""
interface Bank {
    void charge(String customer, int cents);
}

interface Mail {
    /** Throws IllegalStateException when the mail can't be sent. */
    void receipt(String customer);
}

public class Billing {
    private final Bank bank;
    private final Mail mail;

    public Billing(Bank bank, Mail mail) {
        this.bank = bank;
        this.mail = mail;
    }

    /** Charges the customer once, then sends the receipt. Tries the receipt again once when that fails. */
    public void bill(String customer, int cents) {
        try {
            bank.charge(customer, cents);
            mail.receipt(customer);
        } catch (IllegalStateException e) {
            bank.charge(customer, cents);
            mail.receipt(customer);
        }
    }
}
""",
        bug="""        try {
            bank.charge(customer, cents);
            mail.receipt(customer);
        } catch (IllegalStateException e) {
            bank.charge(customer, cents);
            mail.receipt(customer);
        }
""",
        fix="""        bank.charge(customer, cents);
        try {
            mail.receipt(customer);
        } catch (IllegalStateException e) {
            mail.receipt(customer);
        }
""",
        proof="""
var charged = new java.util.ArrayList<Integer>();
var tries = new int[1];
new Billing((customer, cents) -> charged.add(cents), customer -> {
    if (tries[0]++ == 0) throw new IllegalStateException("mail server is down");
}).bill("ann", 500);
assertEquals(java.util.List.of(500), charged);
assertEquals(2, tries[0]);
""",
    ),
    DebugCase(
        name="cause_in_another_class",
        task="why does the nightly report fail?",
        code="""
public class NightlyReport {
    private final ReportStore store;

    public NightlyReport(ReportStore store) {
        this.store = store;
    }

    public String run(String day) {
        return "Report for " + day + ": " + store.load(day);
    }
}

interface ReportStore {
    String load(String day);
}
""",
        bug="",
        fix="",
        proof="",
        log="""java.lang.ArrayIndexOutOfBoundsException: Index 3 out of bounds for length 3
    at com.shop.storage.CsvParser.column(CsvParser.java:41)
    at com.shop.storage.CsvParser.parse(CsvParser.java:22)
    at com.shop.storage.FileReportStore.load(FileReportStore.java:18)
    at NightlyReport.run(NightlyReport.java:10)
""",
    ),
]
