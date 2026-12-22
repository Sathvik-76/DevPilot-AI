package com.shop.order;

import com.shop.customer.Customer;
import com.shop.money.Money;

/** Decides how much a customer saves. */
public class DiscountPolicy {
    static final Money BIG_ORDER = new Money(10_000);

    /** 10 percent for gold customers, 5 percent for orders of 100 euros or more. They don't add up. */
    public int percentFor(Customer customer, Money subtotal) {
        if (customer.isGold()) return 10;
        return subtotal.cents() >= BIG_ORDER.cents() ? 5 : 0;
    }
}
