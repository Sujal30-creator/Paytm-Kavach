"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/**
 * A visible countdown used after the server asks the client to wait (HTTP 429 with Retry-After).
 * While `remainingSeconds` is above zero the interface keeps the action disabled. The request is never repeated
 * automatically: the customer presses the button again when the wait is over.
 */
export function useCooldown() {
  const [remainingSeconds, setRemainingSeconds] = useState(0);
  const timerRef = useRef<number | null>(null);

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const start = useCallback(
    (seconds: number) => {
      clearTimer();
      setRemainingSeconds(seconds);
      timerRef.current = window.setInterval(() => {
        setRemainingSeconds((current) => {
          if (current <= 1) {
            clearTimer();
            return 0;
          }
          return current - 1;
        });
      }, 1000);
    },
    [clearTimer],
  );

  const cancel = useCallback(() => {
    clearTimer();
    setRemainingSeconds(0);
  }, [clearTimer]);

  useEffect(() => clearTimer, [clearTimer]);

  return { remainingSeconds, start, cancel };
}
