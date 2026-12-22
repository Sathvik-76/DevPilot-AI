package com.shop.order;

import java.util.HashMap;
import java.util.Map;
import java.util.Optional;

/** Keeps orders in memory. */
public class OrderRepository {
    private final Map<String, Order> orders = new HashMap<>();

    public void save(String id, Order order) {
        orders.put(id, order);
    }

    /** Empty when there is no order with this id. Never returns null. */
    public Optional<Order> find(String id) {
        return Optional.ofNullable(orders.get(id));
    }
}
