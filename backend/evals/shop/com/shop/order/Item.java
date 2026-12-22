package com.shop.order;

import com.shop.money.Money;

/** One line of an order. The price is for a single piece. */
public record Item(String sku, Money price, int quantity) {
    /** Price times quantity. */
    public Money lineTotal() {
        return new Money(price.cents() * quantity);
    }
}
