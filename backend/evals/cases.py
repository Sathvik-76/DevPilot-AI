from dataclasses import dataclass


@dataclass
class Case:
    name: str
    code: str   # Java with one known bug
    bug: str    # the wrong piece of the code
    fix: str    # what it should be
    proof: str  # a check that fails with the bug and passes with the fix

    @property
    def fixed(self) -> str:
        return self.code.replace(self.bug, self.fix)


CASES = [
    Case(
        name="string_equality",
        code="""
public class TextMatcher {
    /** True when both strings contain the same text. Two nulls count as the same. */
    public static boolean same(String a, String b) {
        return a == b;
    }
}
""",
        bug="a == b",
        fix="java.util.Objects.equals(a, b)",
        proof='assertTrue(TextMatcher.same(new String("hi"), "hi"));',
    ),
    Case(
        name="skips_last_item",
        code="""
public class Totals {
    /** Adds up all values. An empty array gives 0. */
    public static int sum(int[] values) {
        int total = 0;
        for (int i = 0; i < values.length - 1; i++) {
            total += values[i];
        }
        return total;
    }
}
""",
        bug="values.length - 1",
        fix="values.length",
        proof="assertEquals(6, Totals.sum(new int[] {1, 2, 3}));",
    ),
    Case(
        name="int_overflow",
        code="""
public class Range {
    /** The middle of low and high, rounded down. Works for any 0 <= low <= high. */
    public static int middle(int low, int high) {
        return (low + high) / 2;
    }
}
""",
        bug="(low + high) / 2",
        fix="low + (high - low) / 2",
        proof="assertEquals(Integer.MAX_VALUE, Range.middle(Integer.MAX_VALUE, Integer.MAX_VALUE));",
    ),
    Case(
        name="integer_division",
        code="""
public class Progress {
    /** Percentage of tasks done, for example 1 of 4 gives 25.0. total is always above 0. */
    public static double percent(int done, int total) {
        return done / total * 100;
    }
}
""",
        bug="done / total * 100",
        fix="done * 100.0 / total",
        proof="assertEquals(25.0, Progress.percent(1, 4), 0.001);",
    ),
    Case(
        name="leap_year",
        code="""
public class Years {
    /** True when the year is a leap year in the Gregorian calendar. */
    public static boolean isLeap(int year) {
        return year % 4 == 0 && year % 100 != 0;
    }
}
""",
        bug="year % 4 == 0 && year % 100 != 0",
        fix="year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)",
        proof="assertTrue(Years.isLeap(2000));",
    ),
    Case(
        name="boundary",
        code="""
public class Shipping {
    /** Shipping is free for orders of 50 euros or more. */
    public static boolean isFree(int euros) {
        return euros > 50;
    }
}
""",
        bug="euros > 50",
        fix="euros >= 50",
        proof="assertTrue(Shipping.isFree(50));",
    ),
    Case(
        name="max_of_negatives",
        code="""
public class Temperatures {
    /** The highest reading. The array always has at least one value. */
    public static int highest(int[] readings) {
        int highest = 0;
        for (int reading : readings) {
            if (reading > highest) highest = reading;
        }
        return highest;
    }
}
""",
        bug="int highest = 0;",
        fix="int highest = readings[0];",
        proof="assertEquals(-3, Temperatures.highest(new int[] {-5, -3, -9}));",
    ),
    Case(
        name="remove_while_looping",
        code="""
import java.util.ArrayList;
import java.util.List;

public class Cleaner {
    /** Returns a new list without the blank strings. The input has no nulls and is not changed. */
    public static List<String> removeBlank(List<String> items) {
        List<String> result = new ArrayList<>(items);
        for (int i = 0; i < result.size(); i++) {
            if (result.get(i).isBlank()) result.remove(i);
        }
        return result;
    }
}
""",
        bug="result.remove(i);",
        fix="result.remove(i--);",
        proof='assertEquals(java.util.List.of("a"), Cleaner.removeBlank(java.util.List.of("", "", "a")));',
    ),
    Case(
        name="missing_brackets",
        code="""
public class Access {
    /** Admins and owners can edit, but nobody can edit a locked document. */
    public static boolean canEdit(boolean admin, boolean owner, boolean locked) {
        return admin || owner && !locked;
    }
}
""",
        bug="admin || owner && !locked",
        fix="(admin || owner) && !locked",
        proof="assertFalse(Access.canEdit(true, false, true));",
    ),
    Case(
        name="equals_without_hashcode",
        code="""
public class Point {
    private final int x;
    private final int y;

    public Point(int x, int y) {
        this.x = x;
        this.y = y;
    }

    /** Points with the same x and y are equal, also as keys in a HashMap or HashSet. */
    @Override
    public boolean equals(Object other) {
        return other instanceof Point p && p.x == x && p.y == y;
    }
}
""",
        bug="    @Override\n",
        fix="    @Override\n    public int hashCode() { return 31 * x + y; }\n\n    @Override\n",
        proof="assertTrue(new java.util.HashSet<>(java.util.List.of(new Point(1, 2))).contains(new Point(1, 2)));",
    ),
        # Added after the prompts were changed, so the prompts were never tuned on these.
    Case(
        name="discount",
        code="""
public class Discount {
    /** The price after taking a percentage off, for example 200.0 with 10 percent off gives 180.0. */
    public static double apply(double price, int percent) {
        return price * percent / 100;
    }
}
""",
        bug="price * percent / 100",
        fix="price - price * percent / 100",
        proof="assertEquals(180.0, Discount.apply(200.0, 10), 0.001);",
    ),
    Case(
        name="word_count",
        code="""
public class Words {
    /** Counts the words in a text. Words are separated by any amount of whitespace. A blank text has 0 words. */
    public static int count(String text) {
        return text.split(" ").length;
    }
}
""",
        bug='text.split(" ").length',
        fix='text.isBlank() ? 0 : text.trim().split("\\\\s+").length',
                proof='assertEquals(2, Words.count("hello   world"));',
    ),

]