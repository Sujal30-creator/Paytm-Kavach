import type { ReadinessResponse } from "./types";

/**
 * Bounded readiness checking for a hosted backend that can take a while to start (the free demo host may need to
 * start the service and then train the local text models, observed at about 70 seconds on its own).
 *
 * - Only GET /api/v1/health/ready is repeated, and only inside one bounded waiting period. Nothing that changes
 *   data (analysis, assessment, incidents, drafts) is ever repeated by this module or because of it.
 * - One attempt at a time: the next attempt is scheduled only after the previous one has finished.
 * - Polling stops as soon as the backend reports "ready", when the waiting period or the attempt cap is reached,
 *   and when the monitor is stopped (the app unmounts). After that only the customer can start a new period.
 * - Nothing here runs on a schedule while the customer is away and nothing keeps the host awake: a period starts
 *   only when the app opens, when the customer presses "Try again", or after a request the customer made failed.
 */

export interface ReadinessPolicy {
  /** Pauses between attempts, in order. The last value repeats. */
  delaysMs: number[];
  /** No new attempt starts after this much time from the start of the period. */
  windowMs: number;
  /** Hard cap on attempts in one period. */
  maxAttempts: number;
  /** A first check still pending after this long shows the "getting ready" notice (no flash when it is quick). */
  showAfterMs: number;
  /** How long "Kavach is ready" stays after a wait. */
  readyNoticeMs: number;
}

export const READINESS_POLICY: ReadinessPolicy = {
  delaysMs: [3_000, 5_000, 10_000, 15_000],
  windowMs: 150_000,
  maxAttempts: 12,
  showAfterMs: 2_000,
  readyNoticeMs: 6_000,
};

/**
 * - checking: a period has started and nothing is shown yet (a ready backend answers before the notice appears).
 * - waiting: the backend has not answered "ready" yet; more attempts are scheduled. "Getting Kavach ready".
 * - ready: the backend answered "ready". No more requests.
 * - unavailable: the period ended without "ready". A manual "Try again" is offered. No more requests.
 */
export type ReadinessPhase = "checking" | "waiting" | "ready" | "unavailable";

export interface ReadinessState {
  phase: ReadinessPhase;
  /** The last readiness answer. undefined before the first answer, null when the backend could not be reached. */
  readiness: ReadinessResponse | null | undefined;
  /** Attempts made in the current period. */
  attempts: number;
  /** True for a short time after the backend became ready following a visible wait. */
  justBecameReady: boolean;
}

export const INITIAL_READINESS: ReadinessState = {
  phase: "checking",
  readiness: undefined,
  attempts: 0,
  justBecameReady: false,
};

/** The pause before attempt number `attempt + 1`, after `attempt` attempts have failed (attempt >= 1). */
export function delayAfter(attempt: number, policy: ReadinessPolicy = READINESS_POLICY): number {
  const index = Math.min(Math.max(attempt, 1), policy.delaysMs.length) - 1;
  return policy.delaysMs[index];
}

/** Whether another attempt may start `delay` ms from now in a period that started at `startedAt`. */
export function mayContinue(
  startedAt: number,
  now: number,
  attempts: number,
  delay: number,
  policy: ReadinessPolicy = READINESS_POLICY,
): boolean {
  return attempts < policy.maxAttempts && now - startedAt + delay <= policy.windowMs;
}

export interface ReadinessMonitorOptions {
  /** One readiness GET. Must resolve (never reject) and respect the signal. */
  check: (signal: AbortSignal) => Promise<ReadinessResponse | null>;
  onChange: (state: ReadinessState) => void;
  policy?: ReadinessPolicy;
  now?: () => number;
  setTimer?: (callback: () => void, ms: number) => unknown;
  clearTimer?: (handle: unknown) => void;
}

export interface ReadinessMonitor {
  /** Starts a bounded period. Does nothing while a period is running, so requests never overlap. */
  start: () => void;
  /** Stops for good: aborts the attempt in flight and clears every timer. */
  stop: () => void;
  readonly running: boolean;
}

export function createReadinessMonitor(options: ReadinessMonitorOptions): ReadinessMonitor {
  const policy = options.policy ?? READINESS_POLICY;
  const now = options.now ?? (() => Date.now());
  const setTimer = options.setTimer ?? ((callback: () => void, ms: number) => setTimeout(callback, ms));
  const clearTimer = options.clearTimer ?? ((handle: unknown) => clearTimeout(handle as ReturnType<typeof setTimeout>));

  let state: ReadinessState = INITIAL_READINESS;
  let running = false;
  let stopped = false;
  let shownWait = false;
  let startedAt = 0;
  let controller: AbortController | null = null;
  let nextTimer: unknown = null;
  let showTimer: unknown = null;
  let readyTimer: unknown = null;

  const emit = (patch: Partial<ReadinessState>) => {
    state = { ...state, ...patch };
    options.onChange(state);
  };
  const clear = (handle: unknown) => {
    if (handle !== null) clearTimer(handle);
    return null;
  };

  const finish = () => {
    running = false;
    controller = null;
    nextTimer = clear(nextTimer);
    showTimer = clear(showTimer);
  };

  const attempt = () => {
    if (stopped) return;
    nextTimer = null;
    controller = new AbortController();
    const signal = controller.signal;
    const attempts = state.attempts + 1;
    emit({ attempts });
    void options.check(signal).then((result) => {
      if (stopped || signal.aborted) return;
      if (result && result.status === "ready") {
        const wasVisible = shownWait;
        finish();
        emit({ phase: "ready", readiness: result, justBecameReady: wasVisible });
        if (wasVisible) {
          readyTimer = setTimer(() => {
            readyTimer = null;
            if (!stopped) emit({ justBecameReady: false });
          }, policy.readyNoticeMs);
        }
        return;
      }
      const delay = delayAfter(attempts, policy);
      if (mayContinue(startedAt, now(), attempts, delay, policy)) {
        shownWait = true;
        showTimer = clear(showTimer);
        emit({ phase: "waiting", readiness: result });
        nextTimer = setTimer(attempt, delay);
      } else {
        finish();
        emit({ phase: "unavailable", readiness: result });
      }
    });
  };

  return {
    start() {
      if (stopped || running) return;
      running = true;
      // After a visible "could not connect", a successful retry confirms it is ready.
      shownWait = state.phase === "unavailable";
      startedAt = now();
      readyTimer = clear(readyTimer);
      emit({ phase: "checking", attempts: 0, justBecameReady: false });
      showTimer = setTimer(() => {
        showTimer = null;
        if (!stopped && running && state.phase === "checking") {
          shownWait = true;
          emit({ phase: "waiting" });
        }
      }, policy.showAfterMs);
      attempt();
    },
    stop() {
      stopped = true;
      controller?.abort();
      finish();
      readyTimer = clear(readyTimer);
    },
    get running() {
      return running;
    },
  };
}
