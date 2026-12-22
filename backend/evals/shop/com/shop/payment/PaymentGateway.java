package com.shop.payment;

import com.shop.money.Money;

public interface PaymentGateway {
    /** Charges a card. Returns the payment id, or throws PaymentException when the bank refuses. */
    String charge(String cardToken, Money amount) throws PaymentException;

    /** Gives the money of an earlier payment back. */
    void refund(String paymentId) throws PaymentException;
}
