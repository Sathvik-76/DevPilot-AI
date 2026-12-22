package com.shop.stock;

import java.util.HashMap;
import java.util.Map;

public class Warehouse {
    private final Map<String, Integer> stock = new HashMap<>();

    public void receive(String sku, int amount) {
        stock.merge(sku, amount, Integer::sum);
    }

    /** Takes pieces out of stock. Returns false and changes nothing when there are too few. */
    public boolean reserve(String sku, int amount) {
        int available = stock.getOrDefault(sku, 0);
        if (available < amount) return false;
        stock.put(sku, available - amount);
        return true;
    }
}
