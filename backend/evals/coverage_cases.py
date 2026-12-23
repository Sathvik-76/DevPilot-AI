# Correct Java with many branches. Because the code is right, any generated test that fails is a wrong test.
# text_wrapper has one line that no input can reach (continue). So 100 percent is impossible there, and a good agent
# gives up on it instead of inventing a test.
import hashlib
import io
import zipfile

import httpx

CASES = {
    "ticket_price": """
public class TicketPrice {
    /** Price in cents. Under 4 is free, under 18 and from 65 pays half of 1200. On Mondays (day 1) everyone pays 700
     *  at most. Groups of 10 or more get another 10 percent off. Negative ages, days outside 1 to 7 and
     *  groups smaller than 1 are refused with IllegalArgumentException. */
    public static int of(int age, int day, int groupSize) {
        if (age < 0 || day < 1 || day > 7 || groupSize < 1) {
            throw new IllegalArgumentException("bad input");
        }
        if (age < 4) {
            return 0;
        }
        int price = 1200;
        if (age < 18 || age >= 65) {
            price = price / 2;
        }
        if (day == 1 && price > 700) {
            price = 700;
        }
        if (groupSize >= 10) {
            price = price * 90 / 100;
        }
        return price;
    }
}
""",
    "roman_numbers": """
public class Roman {
    /** Reads a Roman number like XIV. A smaller sign before a bigger one is subtracted.
     *  Null, empty text and unknown signs are refused with IllegalArgumentException. */
    public static int parse(String text) {
        if (text == null || text.isEmpty()) {
            throw new IllegalArgumentException("nothing to read");
        }
        int total = 0;
        for (int i = 0; i < text.length(); i++) {
            int value = value(text.charAt(i));
            if (i + 1 < text.length() && value < value(text.charAt(i + 1))) {
                total -= value;
            } else {
                total += value;
            }
        }
        return total;
    }

    private static int value(char sign) {
        switch (sign) {
            case 'I': return 1;
            case 'V': return 5;
            case 'X': return 10;
            case 'L': return 50;
            case 'C': return 100;
            case 'D': return 500;
            case 'M': return 1000;
            default: throw new IllegalArgumentException("unknown sign " + sign);
        }
    }
}
""",
    "door_lock": """
public class DoorLock {
    private final String code;
    private int mistakes = 0;
    private boolean open = false;
    private boolean blocked = false;

    public DoorLock(String code) {
        if (code == null || !code.matches("[0-9]{4}")) {
            throw new IllegalArgumentException("a code has 4 digits");
        }
        this.code = code;
    }

    /** Opens the door with the right code. Three wrong codes in a row block it until reset. */
    public boolean enter(String attempt) {
        if (blocked) {
            return false;
        }
        if (code.equals(attempt)) {
            mistakes = 0;
            open = true;
            return true;
        }
        mistakes++;
        if (mistakes == 3) {
            blocked = true;
            open = false;
        }
        return false;
    }

    /** Only an open door can be closed. */
    public void close() {
        if (!open) {
            throw new IllegalStateException("already closed");
        }
        open = false;
    }

    /** Lifts the block. The master key is the code backwards. */
    public boolean reset(String masterKey) {
        if (!new StringBuilder(code).reverse().toString().equals(masterKey)) {
            return false;
        }
        blocked = false;
        mistakes = 0;
        return true;
    }

    public boolean isOpen() {
        return open;
    }

    public boolean isBlocked() {
        return blocked;
    }
}
""",
    "text_wrapper": """
import java.util.ArrayList;
import java.util.List;

public class TextWrapper {
    /** Splits text into lines of at most width characters, at spaces. Words longer than width are cut.
     *  Extra whitespace is dropped. A width below 1 is refused with IllegalArgumentException. */
    public static List<String> wrap(String text, int width) {
        if (width < 1) {
            throw new IllegalArgumentException("width must be at least 1");
        }
        List<String> lines = new ArrayList<>();
        if (text == null || text.isBlank()) {
            return lines;
        }
        StringBuilder line = new StringBuilder();
        for (String word : text.trim().split("\\\\s+")) {
            if (line.length() > 0 && line.length() + 1 + word.length() > width) {
                lines.add(line.toString());
                line.setLength(0);
            }
            while (word.length() > width) {
                lines.add(word.substring(0, width));
                word = word.substring(width);
            }
            if (word.isEmpty()) {
                continue;
            }
            if (line.length() > 0) {
                line.append(' ');
            }
            line.append(word);
        }
        if (line.length() > 0) {
            lines.add(line.toString());
        }
        return lines;
    }
}
""",
}

# Bigger classes that we didn't write, from Apache Commons Lang. They have been used for years, so a failing test is most
# likely a wrong test. Downloaded instead of copied, to keep other people's code out of this repository.
# The model may have seen them in its training, so the numbers can look better than for private code.
LIBRARY = "https://maven-central.storage-download.googleapis.com/maven2/org/apache/commons/commons-lang3/3.20.0/commons-lang3-3.20.0-sources.jar"
LIBRARY_SHA256 = "eec245e820ec2800a1780cf756aefb427c1c6170e06902e67ac15b6910ce6335"
LARGER = ["org/apache/commons/lang3/math/Fraction.java", "org/apache/commons/lang3/Range.java",
          "org/apache/commons/lang3/util/FluentBitSet.java"]


def larger_cases() -> dict[str, str]:
    jar = httpx.get(LIBRARY, timeout=60).raise_for_status().content
    if hashlib.sha256(jar).hexdigest() != LIBRARY_SHA256:
        raise ValueError("The downloaded library is not the file we expect")
    with zipfile.ZipFile(io.BytesIO(jar)) as files:
        return {path.split("/")[-1].removesuffix(".java"): files.read(path).decode() for path in LARGER}
