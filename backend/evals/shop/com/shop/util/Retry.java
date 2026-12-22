package com.shop.util;

import java.util.concurrent.Callable;

public class Retry {
    /** Runs the action again when it throws, waiting twice as long each time. Rethrows the last error. */
    public static <T> T withBackoff(int attempts, long waitMillis, Callable<T> action) throws Exception {
        for (int attempt = 1; ; attempt++) {
            try {
                return action.call();
            } catch (Exception error) {
                if (attempt == attempts) throw error;
                Thread.sleep(waitMillis);
                waitMillis *= 2;
            }
        }
    }
}
