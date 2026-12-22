package com.shop.util;

import java.util.List;

public class CsvWriter {
    /** One CSV line. Fields with a comma, quote or line break are quoted. */
    public static String line(List<String> fields) {
        return String.join(",", fields.stream().map(CsvWriter::escape).toList());
    }

    private static String escape(String field) {
        if (!field.matches("(?s).*[,\"\n].*")) return field;
        return '"' + field.replace("\"", "\"\"") + '"';
    }
}
