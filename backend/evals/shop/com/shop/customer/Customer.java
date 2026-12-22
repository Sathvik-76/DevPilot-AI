package com.shop.customer;

/** A registered customer. The email is always lower case. */
public class Customer {
    private final String email;
    private int points;

    public Customer(String email) {
        this.email = email.toLowerCase();
    }

    public String email() {
        return email;
    }

    /** Gold starts at 1000 loyalty points. */
    public boolean isGold() {
        return points >= 1000;
    }

    /** Adds loyalty points. Negative values are refused. */
    public void addPoints(int extra) {
        if (extra < 0) throw new IllegalArgumentException("Points can't be negative");
        points += extra;
    }
}
