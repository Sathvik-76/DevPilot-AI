# Harder cases than the ones in cases.py: longer classes that keep several promises and break exactly one.
# The broken promise is always written down, so a careful reader can find the bug. Written before any model saw them.
from evals.cases import Case

HARD_CASES = [
    Case(
        name="lru_cache",
        code="""
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.Map;

/**
 * Remembers a limited number of values. When it is full and a new key comes in, the key that was used
 * longest ago is dropped. Reading a value with get and storing one with put both count as using its key.
 */
public class RecentCache {
    private final int capacity;
    private final Map<String, String> values = new HashMap<>();
    private final LinkedHashSet<String> order = new LinkedHashSet<>(); // used longest ago comes first

    /** The capacity is always at least 1. */
    public RecentCache(int capacity) {
        this.capacity = capacity;
    }

    /** The stored value, or null when the key is not in the cache. */
    public String get(String key) {
        if (!values.containsKey(key)) {
            return null;
        }
        markUsed(key);
        return values.get(key);
    }

    /** Stores a value. Storing a key again replaces its value, and no other key is dropped for that. */
    public void put(String key, String value) {
        if (values.size() == capacity) {
            String oldest = order.iterator().next();
            order.remove(oldest);
            values.remove(oldest);
        }
        values.put(key, value);
        markUsed(key);
    }

    /** True when the key is in the cache. Asking this does not count as using the key. */
    public boolean contains(String key) {
        return values.containsKey(key);
    }

    public int size() {
        return values.size();
    }

    private void markUsed(String key) {
        order.remove(key);
        order.add(key);
    }
}
""",
        bug="if (values.size() == capacity) {",
        fix="if (!values.containsKey(key) && values.size() == capacity) {",
        proof='RecentCache c = new RecentCache(2); c.put("a", "1"); c.put("b", "2"); c.put("b", "3"); assertTrue(c.contains("a"));',
    ),
    Case(
        name="room_booking",
        code="""
import java.util.ArrayList;
import java.util.List;

/** Bookings of one meeting room on one day. Times are minutes after midnight. */
public class RoomCalendar {
    /** A booking from start up to, but not including, end. The start is always before the end. */
    public record Booking(int start, int end) {
        int length() {
            return end - start;
        }
    }

    private final List<Booking> bookings = new ArrayList<>();

    /**
     * Books the room and returns true. Returns false and changes nothing when any part of the time is already taken.
     * A booking may start at the minute another one ends.
     */
    public boolean book(int start, int end) {
        for (Booking other : bookings) {
            boolean startsInside = start >= other.start() && start < other.end();
            boolean endsInside = end > other.start() && end <= other.end();
            if (startsInside || endsInside) {
                return false;
            }
        }
        bookings.add(new Booking(start, end));
        return true;
    }

    /** Cancels the booking with exactly this start. Returns false when there is none. */
    public boolean cancel(int start) {
        return bookings.removeIf(booking -> booking.start() == start);
    }

    /** True when nobody has the room at this minute. */
    public boolean isFree(int minute) {
        return bookings.stream().noneMatch(booking -> minute >= booking.start() && minute < booking.end());
    }

    /** How many minutes of the day are booked. */
    public int minutesBooked() {
        return bookings.stream().mapToInt(Booking::length).sum();
    }
}
""",
        bug="if (startsInside || endsInside) {",
        fix="if (startsInside || endsInside || (start < other.start() && end > other.end())) {",
        proof="RoomCalendar c = new RoomCalendar(); c.book(600, 660); assertFalse(c.book(540, 720));",
    ),
    Case(
        name="split_bill",
        code="""
/** Splits an amount of money without losing a cent. */
public class BillSplitter {
    /**
     * Splits the amount in proportion to the weights. The parts always add up to the amount.
     * Every part is rounded down first. The cents that are left go to the first people with a weight above 0,
     * one cent each. Somebody with weight 0 never pays anything.
     * The amount and the weights are never negative, and at least one weight is above 0.
     * The amount is at most 100 million cents.
     */
    public static long[] split(long cents, int[] weights) {
        long totalWeight = 0;
        for (int weight : weights) {
            totalWeight += weight;
        }

        long[] parts = new long[weights.length];
        long left = cents;
        for (int i = 0; i < weights.length; i++) {
            parts[i] = cents * weights[i] / totalWeight;
            left -= parts[i];
        }

        for (int i = 0; left > 0; i++) {
            parts[i]++;
            left--;
        }
        return parts;
    }

    /** Splits the amount so that nobody pays more than one cent more than somebody else. There is at least 1 person. */
    public static long[] splitEvenly(long cents, int people) {
        int[] weights = new int[people];
        java.util.Arrays.fill(weights, 1);
        return split(cents, weights);
    }

    /** Shows cents as an amount, for example 1205 as 12.05. The amount is never negative. */
    public static String format(long cents) {
        return cents / 100 + "." + (cents % 100 < 10 ? "0" : "") + cents % 100;
    }
}
""",
        bug="            parts[i]++;\n            left--;\n",
        fix="            if (weights[i] > 0) {\n                parts[i]++;\n                left--;\n            }\n",
        proof="assertArrayEquals(new long[] {0, 51, 50}, BillSplitter.split(101, new int[] {0, 1, 1}));",
    ),
    Case(
        name="rate_limiter",
        code="""
import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashMap;
import java.util.Map;

/**
 * Limits how many calls each user can make in any window of time.
 * Only accepted calls count towards the limit. Refused calls don't.
 */
public class RateLimiter {
    private final int limit;
    private final long windowMillis;
    private final Map<String, Deque<Long>> calls = new HashMap<>();

    /** Both numbers are always above 0. */
    public RateLimiter(int limit, long windowMillis) {
        this.limit = limit;
        this.windowMillis = windowMillis;
    }

    /**
     * True when the user may make a call now. The time never goes back between two calls.
     * A call stops counting as soon as it is windowMillis old.
     */
    public boolean allow(String user, long nowMillis) {
        Deque<Long> times = calls.computeIfAbsent(user, name -> new ArrayDeque<>());
        dropOld(times, nowMillis);
        times.addLast(nowMillis);
        return times.size() <= limit;
    }

    /** How many calls the user can still make right now. Asking this does not use one up. */
    public int remaining(String user, long nowMillis) {
        Deque<Long> times = calls.get(user);
        if (times == null) {
            return limit;
        }
        dropOld(times, nowMillis);
        return Math.max(0, limit - times.size());
    }

    private void dropOld(Deque<Long> times, long nowMillis) {
        while (!times.isEmpty() && nowMillis - times.peekFirst() >= windowMillis) {
            times.removeFirst();
        }
    }
}
""",
        bug="        times.addLast(nowMillis);\n        return times.size() <= limit;\n",
        fix="        if (times.size() >= limit) {\n            return false;\n        }\n"
            "        times.addLast(nowMillis);\n        return true;\n",
        proof='RateLimiter r = new RateLimiter(1, 100); r.allow("a", 0); r.allow("a", 50); assertTrue(r.allow("a", 100));',
    ),
    Case(
        name="version_order",
        code="""
/** Compares version numbers such as 1.4.0 and 2.0.0-beta.2. All versions have three numbers and are well formed. */
public class Versions {
    /**
     * Below 0 when a is older than b, 0 when they are the same, above 0 when a is newer.
     * The three numbers are compared first, from left to right. When they are the same:
     * - a version with a label (the part after the first -) is older than the one without a label
     * - labels are compared part by part, and the parts are separated by dots
     * - two parts that are both numbers are compared as numbers, other parts are compared as text
     * - a part that is a number is always older than a part that is text
     * - when one label has more parts and all parts before are the same, the longer one is newer
     */
    public static int compare(String a, String b) {
        String[] first = a.split("-", 2);
        String[] second = b.split("-", 2);
        int result = compareParts(first[0].split("\\\\."), second[0].split("\\\\."));
        if (result != 0) {
            return result;
        }
        if (first.length != second.length) {
            return first.length - second.length;
        }
        return first.length == 1 ? 0 : compareParts(first[1].split("\\\\."), second[1].split("\\\\."));
    }

    /** The newer of the two versions. */
    public static String newest(String a, String b) {
        return compare(a, b) >= 0 ? a : b;
    }

    private static int compareParts(String[] a, String[] b) {
        for (int i = 0; i < Math.min(a.length, b.length); i++) {
            int result = comparePart(a[i], b[i]);
            if (result != 0) {
                return result;
            }
        }
        return a.length - b.length;
    }

    private static int comparePart(String a, String b) {
        boolean aIsNumber = a.matches("[0-9]+");
        boolean bIsNumber = b.matches("[0-9]+");
        if (aIsNumber && bIsNumber) {
            return new java.math.BigInteger(a).compareTo(new java.math.BigInteger(b));
        }
        if (aIsNumber != bIsNumber) {
            return aIsNumber ? -1 : 1;
        }
        return a.compareTo(b);
    }
}
""",
        bug="return first.length - second.length;",
        fix="return second.length - first.length;",
        proof='assertTrue(Versions.compare("1.0.0-beta", "1.0.0") < 0);',
    ),
    Case(
        name="csv_line",
        code="""
import java.util.ArrayList;
import java.util.List;

/** Reads and writes single lines of a CSV file. */
public class CsvLine {
    /**
     * Splits a line into its fields. Fields are separated by commas.
     * A field in double quotes can contain commas, and two double quotes inside it stand for one.
     * Spaces are kept. A line with n separating commas always has n + 1 fields, and fields can be empty.
     * Quotes are always closed.
     */
    public static List<String> parse(String line) {
        List<String> fields = new ArrayList<>();
        StringBuilder field = new StringBuilder();
        boolean quoted = false;
        for (int i = 0; i < line.length(); i++) {
            char c = line.charAt(i);
            if (quoted) {
                if (c != '"') {
                    field.append(c);
                } else if (i + 1 < line.length() && line.charAt(i + 1) == '"') {
                    field.append('"');
                    i++;
                } else {
                    quoted = false;
                }
            } else if (c == '"') {
                quoted = true;
            } else if (c == ',') {
                fields.add(field.toString());
                field.setLength(0);
            } else {
                field.append(c);
            }
        }
        if (field.length() > 0) {
            fields.add(field.toString());
        }
        return fields;
    }

    /** Writes fields as one line that parse reads back as the same fields. There is at least one field. */
    public static String write(List<String> fields) {
        StringBuilder line = new StringBuilder();
        for (int i = 0; i < fields.size(); i++) {
            String field = fields.get(i);
            if (i > 0) {
                line.append(',');
            }
            boolean needsQuotes = field.contains(",") || field.contains("\\"");
            line.append(needsQuotes ? '"' + field.replace("\\"", "\\"\\"") + '"' : field);
        }
        return line.toString();
    }
}
""",
        bug="        if (field.length() > 0) {\n            fields.add(field.toString());\n        }\n",
        fix="        fields.add(field.toString());\n",
        proof='assertEquals(java.util.List.of("a", ""), CsvLine.parse("a,"));',
    ),
    Case(
        name="build_order",
        code="""
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Finds the order in which modules must be built. */
public class BuildOrder {
    private final Map<String, List<String>> needs;
    private final Set<String> path = new HashSet<>(); // the modules between the one we started with and this one
    private final List<String> order = new ArrayList<>();

    private BuildOrder(Map<String, List<String>> needs) {
        this.needs = needs;
    }

    /**
     * Lists every module once, after all modules it needs. The map says which modules each module needs directly.
     * A module that needs nothing may be missing from the keys. Several modules may need the same one.
     * Throws IllegalStateException when modules need each other in a circle, because then there is no order.
     */
    public static List<String> of(Map<String, List<String>> needs) {
        BuildOrder build = new BuildOrder(needs);
        for (String module : needs.keySet()) {
            build.visit(module);
        }
        return build.order;
    }

    private void visit(String module) {
        if (!path.add(module)) {
            throw new IllegalStateException("circle at " + module);
        }
        if (order.contains(module)) {
            return;
        }
        for (String needed : needs.getOrDefault(module, List.of())) {
            visit(needed);
        }
        path.remove(module);
        order.add(module);
    }
}
""",
        bug="        if (!path.add(module)) {\n            throw new IllegalStateException(\"circle at \" + module);\n        }\n"
            "        if (order.contains(module)) {\n            return;\n        }\n",
        fix="        if (order.contains(module)) {\n            return;\n        }\n"
            "        if (!path.add(module)) {\n            throw new IllegalStateException(\"circle at \" + module);\n        }\n",
        proof='java.util.List<String> d = java.util.List.of("d");'
              ' assertEquals(4, BuildOrder.of(java.util.Map.of("a", d, "b", d, "c", d)).size());',
    ),
    Case(
        name="billing_dates",
        code="""
import java.time.LocalDate;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;

/** A subscription that is paid once a month. */
public class Subscription {
    private final LocalDate start;

    public Subscription(LocalDate start) {
        this.start = start;
    }

    /**
     * The first payment dates, beginning with the start date. The count is never negative.
     * Every payment is on the same day of the month as the start date.
     * In a month that is too short for that, it is on the last day of the month.
     */
    public List<LocalDate> payments(int count) {
        List<LocalDate> dates = new ArrayList<>();
        LocalDate date = start;
        for (int i = 0; i < count; i++) {
            dates.add(date);
            date = date.plusMonths(1);
        }
        return dates;
    }

    /** How many days there are from today to the end of the trial. 0 when the trial is over. */
    public long trialDaysLeft(LocalDate today, int trialDays) {
        long left = ChronoUnit.DAYS.between(today, start.plusDays(trialDays));
        return Math.max(0, left);
    }

    /** True from the start date on. */
    public boolean hasStarted(LocalDate today) {
        return !today.isBefore(start);
    }
}
""",
        bug="date = date.plusMonths(1);",
        fix="date = start.plusMonths(i + 1);",
        proof="assertEquals(java.time.LocalDate.of(2025, 3, 31),"
              " new Subscription(java.time.LocalDate.of(2025, 1, 31)).payments(3).get(2));",
    ),
    Case(
        name="opening_hours",
        code="""
import java.time.DayOfWeek;
import java.time.LocalDateTime;
import java.time.LocalTime;
import java.util.EnumMap;
import java.util.Map;

/** The opening hours of a bar for every day of the week. */
public class OpeningHours {
    private record Hours(LocalTime opens, LocalTime closes) {
        boolean pastMidnight() {
            return closes.isBefore(opens);
        }
    }

    private final Map<DayOfWeek, Hours> week = new EnumMap<>(DayOfWeek.class);

    /**
     * Sets the hours of one day. A closing time before the opening time means that the bar closes on the next day:
     * Friday from 20:00 to 02:00 is open until 2 at night on Saturday. The two times are never the same.
     * The hours of two days never overlap.
     */
    public void set(DayOfWeek day, LocalTime opens, LocalTime closes) {
        week.put(day, new Hours(opens, closes));
    }

    /** True when the bar is open. It is open at the opening time and closed at the closing time. */
    public boolean isOpen(LocalDateTime when) {
        LocalTime time = when.toLocalTime();
        Hours today = week.get(when.getDayOfWeek());
        if (today == null) {
            return false;
        }
        if (today.pastMidnight()) {
            return !time.isBefore(today.opens()) || time.isBefore(today.closes());
        }
        return !time.isBefore(today.opens()) && time.isBefore(today.closes());
    }

    /** True when the bar opens at some time on this day. */
    public boolean opensOn(DayOfWeek day) {
        return week.containsKey(day);
    }
}
""",
        bug="""        Hours today = week.get(when.getDayOfWeek());
        if (today == null) {
            return false;
        }
        if (today.pastMidnight()) {
            return !time.isBefore(today.opens()) || time.isBefore(today.closes());
        }
        return !time.isBefore(today.opens()) && time.isBefore(today.closes());
""",
        fix="""        Hours yesterday = week.get(when.getDayOfWeek().minus(1));
        if (yesterday != null && yesterday.pastMidnight() && time.isBefore(yesterday.closes())) {
            return true;
        }
        Hours today = week.get(when.getDayOfWeek());
        if (today == null || time.isBefore(today.opens())) {
            return false;
        }
        return today.pastMidnight() || time.isBefore(today.closes());
""",
        proof="OpeningHours h = new OpeningHours();"
              " h.set(java.time.DayOfWeek.FRIDAY, java.time.LocalTime.of(20, 0), java.time.LocalTime.of(2, 0));"
              " assertTrue(h.isOpen(java.time.LocalDateTime.of(2025, 1, 4, 1, 0)));",  # a Saturday
    ),
    Case(
        name="retry_delay",
        code="""
/** Says how long to wait before trying a failed call again. */
public class Backoff {
    private final long firstMillis;
    private final long maxMillis;

    /** The first delay is above 0 and never above the maximum. The maximum is at most one day. */
    public Backoff(long firstMillis, long maxMillis) {
        this.firstMillis = firstMillis;
        this.maxMillis = maxMillis;
    }

    /**
     * The delay before a retry. Retry 0 waits for the first delay, and every next one twice as long as the one before,
     * but never longer than the maximum. This holds for any number of retries. The number is never negative.
     */
    public long delay(int retry) {
        return Math.min(maxMillis, firstMillis << retry);
    }

    /** The time spent waiting when this many retries were made. */
    public long totalDelay(int retries) {
        long total = 0;
        for (int retry = 0; retry < retries; retry++) {
            total += delay(retry);
        }
        return total;
    }

    /** True for the HTTP codes where a retry can help: 429 and everything from 500 to 599. */
    public static boolean canRetry(int httpCode) {
        return httpCode == 429 || (httpCode >= 500 && httpCode <= 599);
    }
}
""",
        bug="        return Math.min(maxMillis, firstMillis << retry);\n",
        fix="""        long delay = firstMillis;
        for (int i = 0; i < retry && delay < maxMillis; i++) {
            delay = delay > maxMillis / 2 ? maxMillis : delay * 2;
        }
        return delay;
""",
        proof="assertEquals(30000, new Backoff(1000, 30000).delay(64));",
    ),
    Case(
        name="stock_reservation",
        code="""
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Knows how many pieces of each product are in stock. */
public class StockRoom {
    /** One line of an order. The amount is always above 0. */
    public record Line(String product, int amount) {}

    private final Map<String, Integer> stock = new HashMap<>();

    /** Adds pieces to the stock. The amount is always above 0. */
    public void deliver(String product, int amount) {
        stock.merge(product, amount, Integer::sum);
    }

    /** How many pieces are in stock. 0 for a product we never had. */
    public int inStock(String product) {
        return stock.getOrDefault(product, 0);
    }

    /**
     * Takes everything an order needs out of stock and returns true.
     * When there are too few pieces for the whole order, it returns false and the stock stays as it was.
     * An order can have several lines with the same product.
     */
    public boolean take(List<Line> order) {
        for (Line line : order) {
            if (inStock(line.product()) < line.amount()) {
                return false;
            }
        }
        for (Line line : order) {
            stock.merge(line.product(), -line.amount(), Integer::sum);
        }
        return true;
    }
}
""",
        bug="""        for (Line line : order) {
            if (inStock(line.product()) < line.amount()) {
                return false;
            }
        }
""",
        fix="""        Map<String, Long> needed = new HashMap<>();
        for (Line line : order) {
            needed.merge(line.product(), (long) line.amount(), Long::sum);
        }
        for (String product : needed.keySet()) {
            if (inStock(product) < needed.get(product)) {
                return false;
            }
        }
""",
        proof='StockRoom s = new StockRoom(); s.deliver("pen", 3);'
              ' assertFalse(s.take(java.util.List.of(new StockRoom.Line("pen", 2), new StockRoom.Line("pen", 2))));',
    ),
    Case(
        name="event_search",
        code="""
/** Finds events in a log. The times are sorted from early to late, and several events can have the same time. */
public class EventLog {
    private final long[] times;

    public EventLog(long[] times) {
        this.times = times.clone();
    }

    /** The position of the first event at this time or later. The number of events when there is none. */
    public int firstFrom(long time) {
        int low = 0;
        int high = times.length;
        while (low < high) {
            int middle = low + (high - low) / 2;
            if (times[middle] == time) {
                return middle;
            }
            if (times[middle] < time) {
                low = middle + 1;
            } else {
                high = middle;
            }
        }
        return low;
    }

    /** How many events there are from one time up to, but not including, another. The first time is never the later one. */
    public int countBetween(long from, long to) {
        return firstFrom(to) - firstFrom(from);
    }

    /** True when at least one event has exactly this time. */
    public boolean hasEventAt(long time) {
        int position = firstFrom(time);
        return position < times.length && times[position] == time;
    }
}
""",
        bug="            if (times[middle] == time) {\n                return middle;\n            }\n",
        fix="",
        proof="assertEquals(0, new EventLog(new long[] {5, 5, 5}).firstFrom(5));",
    ),
]
