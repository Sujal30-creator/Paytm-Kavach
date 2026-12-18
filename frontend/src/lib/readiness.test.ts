import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { createReadinessMonitor, delayAfter, mayContinue, READINESS_POLICY, type ReadinessState } from "./readiness.ts";
import type { ReadinessResponse } from "./types";

const READY: ReadinessResponse = {
  status: "ready",
  version: "1",
  modes: { ai_provider: "mock", ai_execution_mode: "mock" },
  dependencies: {},
} as ReadinessResponse;
const NOT_READY = { ...READY, status: "not_ready" } as ReadinessResponse;

/** A manual clock and timer queue: nothing runs until the test advances time. */
function harness(answers: (ReadinessResponse | null | "hang")[]) {
  let time = 0;
  let nextId = 1;
  const timers = new Map<number, { at: number; fn: () => void }>();
  const states: ReadinessState[] = [];
  const signals: AbortSignal[] = [];
  let inFlight = 0;
  let maxInFlight = 0;
  let calls = 0;
  const monitor = createReadinessMonitor({
    now: () => time,
    setTimer: (fn, ms) => {
      const id = nextId++;
      timers.set(id, { at: time + ms, fn });
      return id;
    },
    clearTimer: (id) => timers.delete(id as number),
    onChange: (s) => states.push(s),
    check: (signal) => {
      calls += 1;
      signals.push(signal);
      const answer = answers[Math.min(calls - 1, answers.length - 1)];
      inFlight += 1;
      maxInFlight = Math.max(maxInFlight, inFlight);
      if (answer === "hang") {
        return new Promise((resolve) => signal.addEventListener("abort", () => { inFlight -= 1; resolve(null); }));
      }
      return Promise.resolve(answer).finally(() => { inFlight -= 1; });
    },
  });
  const flush = () => new Promise((resolve) => setImmediate(resolve));
  /** Advance the clock by `ms`, running due timers in order and letting answers settle. */
  async function advance(ms: number) {
    const end = time + ms;
    await flush();
    for (;;) {
      const due = [...timers.entries()].filter(([, t]) => t.at <= end).sort((a, b) => a[1].at - b[1].at)[0];
      if (!due) break;
      timers.delete(due[0]);
      time = due[1].at;
      due[1].fn();
      await flush();
    }
    time = end;
    await flush();
  }
  return {
    monitor,
    states,
    signals,
    advance,
    get calls() { return calls; },
    get maxInFlight() { return maxInFlight; },
    get last() { return states.at(-1)!; },
    get pendingTimers() { return timers.size; },
  };
}

describe("readiness policy", () => {
  it("backs off 3, 5, 10 then 15 seconds and stays at 15", () => {
    assert.deepEqual([1, 2, 3, 4, 5, 9].map((n) => delayAfter(n)), [3000, 5000, 10000, 15000, 15000, 15000]);
  });
  it("is bounded by the waiting period and the attempt cap", () => {
    assert.equal(mayContinue(0, 140_000, 3, 10_000), true);
    assert.equal(mayContinue(0, 140_001, 3, 10_000), false);
    assert.equal(mayContinue(0, 0, READINESS_POLICY.maxAttempts, 3_000), false);
    assert.equal(READINESS_POLICY.windowMs, 150_000);
  });
});

describe("readiness monitor", () => {
  it("backend immediately ready: one GET, no notice, nothing scheduled afterwards", async () => {
    const h = harness([READY]);
    h.monitor.start();
    await h.advance(0);
    assert.equal(h.calls, 1);
    assert.equal(h.last.phase, "ready");
    assert.equal(h.last.justBecameReady, false);
    assert.ok(!h.states.some((s) => s.phase === "waiting"), "the getting-ready notice never appeared");
    await h.advance(600_000);
    assert.equal(h.calls, 1);
    assert.equal(h.pendingTimers, 0);
  });

  it("temporarily unavailable, then ready: waits, retries with back-off, then announces ready once", async () => {
    const h = harness([null, NOT_READY, READY]);
    h.monitor.start();
    await h.advance(0);
    assert.equal(h.last.phase, "waiting");
    assert.equal(h.last.readiness, null);
    await h.advance(2_999);
    assert.equal(h.calls, 1, "no attempt before the 3 s pause");
    await h.advance(1);
    assert.equal(h.calls, 2);
    assert.equal((h.last.readiness as ReadinessResponse | null)?.status, "not_ready");
    await h.advance(5_000);
    assert.equal(h.calls, 3);
    assert.equal(h.last.phase, "ready");
    assert.equal(h.last.justBecameReady, true);
    await h.advance(READINESS_POLICY.readyNoticeMs);
    assert.equal(h.last.justBecameReady, false);
    await h.advance(600_000);
    assert.equal(h.calls, 3);
    assert.equal(h.maxInFlight, 1, "attempts never overlap");
  });

  it("persistently unavailable: stops within the waiting period and offers a manual retry", async () => {
    const h = harness([null]);
    h.monitor.start();
    await h.advance(1_000_000);
    assert.equal(h.last.phase, "unavailable");
    assert.ok(h.calls <= READINESS_POLICY.maxAttempts);
    assert.ok(h.calls >= 8, `bounded but patient (${h.calls} attempts)`);
    assert.equal(h.pendingTimers, 0, "nothing scheduled after the period");
    const before = h.calls;
    await h.advance(1_000_000);
    assert.equal(h.calls, before, "no further requests without the customer");
  });

  it("manual retry starts one new bounded period and can reach ready", async () => {
    const answers: (ReadinessResponse | null)[] = Array(READINESS_POLICY.maxAttempts).fill(null);
    const h = harness([...answers, READY]);
    h.monitor.start();
    await h.advance(1_000_000);
    assert.equal(h.last.phase, "unavailable");
    h.monitor.start();
    assert.equal(h.last.phase, "checking");
    assert.equal(h.last.attempts, 1);
    await h.advance(0);
    assert.equal(h.last.phase, "ready");
    assert.equal(h.last.justBecameReady, true);
  });

  it("start while a period is running does nothing (no overlapping requests)", async () => {
    const h = harness(["hang"]);
    h.monitor.start();
    h.monitor.start();
    h.monitor.start();
    await h.advance(1_000);
    assert.equal(h.calls, 1);
    assert.equal(h.maxInFlight, 1);
  });

  it("a slow first answer shows the notice after 2 s, not before", async () => {
    const h = harness(["hang"]);
    h.monitor.start();
    await h.advance(1_999);
    assert.equal(h.last.phase, "checking");
    await h.advance(1);
    assert.equal(h.last.phase, "waiting");
  });

  it("stop aborts the attempt in flight and clears every timer (unmount)", async () => {
    const h = harness(["hang"]);
    h.monitor.start();
    await h.advance(2_500);
    const count = h.states.length;
    h.monitor.stop();
    assert.equal(h.signals[0].aborted, true);
    assert.equal(h.pendingTimers, 0);
    await h.advance(1_000_000);
    assert.equal(h.calls, 1);
    assert.equal(h.states.length, count, "no state change after stop");
    h.monitor.start();
    assert.equal(h.calls, 1, "a stopped monitor never starts again");
  });
});
