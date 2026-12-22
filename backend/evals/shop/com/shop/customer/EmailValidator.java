package com.shop.customer;

import java.util.regex.Pattern;

public class EmailValidator {
    private static final Pattern PATTERN = Pattern.compile("[^@\\s]+@[^@\\s]+\\.[^@\\s]+");

    /** True when the text looks like name@host.tld. Null is not valid. */
    public static boolean isValid(String email) {
        return email != null && PATTERN.matcher(email).matches();
    }
}
