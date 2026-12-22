package com.shop.money;

/** An amount in cents, so we never lose a cent to rounding. */
public record Money(long cents) {
    /** Turns euros into money, for example 12.5 gives 1250 cents. */
    public static Money ofEuros(double euros) {
        return new Money(Math.round(euros * 100));
    }

    public Money plus(Money other) {
        return new Money(cents + other.cents);
    }

    /** Takes a percentage off, rounded down in the customer's favour. */
    public Money minusPercent(int percent) {
        return new Money(cents * (100 - percent) / 100);
    }

    /** The amount for people to read, for example "12.50 EUR". */
    public String format() {
        return "%d.%02d EUR".formatted(cents / 100, cents % 100);
    }
}
