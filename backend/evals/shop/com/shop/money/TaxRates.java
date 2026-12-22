package com.shop.money;

import java.util.Map;

/** VAT per country. */
public class TaxRates {
    private static final Map<String, Integer> PERCENT = Map.of("DE", 19, "FR", 20, "LU", 17);

    /** The VAT percentage for a two-letter country code. Throws for a country we don't ship to. */
    public static int percentFor(String country) {
        Integer percent = PERCENT.get(country);
        if (percent == null) throw new IllegalArgumentException("No tax rate for " + country);
        return percent;
    }
}
