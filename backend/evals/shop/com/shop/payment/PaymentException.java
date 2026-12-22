package com.shop.payment;

/** The bank refused. Trying again can only help when it is temporary. */
public class PaymentException extends Exception {
    private final boolean temporary;

    public PaymentException(String message, boolean temporary) {
        super(message);
        this.temporary = temporary;
    }

    public boolean isTemporary() {
        return temporary;
    }
}
