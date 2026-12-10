import { useCallback, useEffect, useState } from "react";

/** Seconds a visitor waits between "resend code" requests. Client-side courtesy only. */
export const RESEND_COOLDOWN_SECONDS = 60;

export function formatCooldown(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

/** Countdown used to space out resend requests; `start()` (re)arms it. */
export function useResendCooldown(initialSeconds = 0) {
  const [remaining, setRemaining] = useState(initialSeconds);

  useEffect(() => {
    if (remaining <= 0) return;
    const id = window.setTimeout(() => setRemaining((r) => Math.max(0, r - 1)), 1000);
    return () => window.clearTimeout(id);
  }, [remaining]);

  const start = useCallback((seconds = RESEND_COOLDOWN_SECONDS) => setRemaining(seconds), []);

  return { remaining, start, label: formatCooldown(remaining) };
}
