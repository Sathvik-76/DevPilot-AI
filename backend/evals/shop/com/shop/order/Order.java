package com.shop.order;

import com.shop.customer.Customer;
import com.shop.money.Money;
import java.util.List;

public class Order {
    public enum Status { NEW, PAID, SHIPPED, CANCELLED }

    private final Customer customer;
    private final List<Item> items;
    private Status status = Status.NEW;

    public Order(Customer customer, List<Item> items) {
        this.customer = customer;
        this.items = List.copyOf(items);
    }

    /** Sum of all lines, before discounts and tax. */
    public Money subtotal() {
        Money sum = new Money(0);
        for (Item item : items) sum = sum.plus(item.lineTotal());
        return sum;
    }

    /** Only new and paid orders can be cancelled. A shipped one has to be returned. */
    public void cancel() {
        if (status == Status.SHIPPED) throw new IllegalStateException("Already shipped");
        status = Status.CANCELLED;
    }

    public void markPaid() {
        status = Status.PAID;
    }

    public Customer customer() {
        return customer;
    }

    public List<Item> items() {
        return items;
    }

    public Status status() {
        return status;
    }
}
