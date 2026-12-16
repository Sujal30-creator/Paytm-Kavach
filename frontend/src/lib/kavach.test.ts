import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";
import {
  TIMEOUT_AI_MS,
  TIMEOUT_QUICK_MS,
  analyseText,
  assessPayment,
  classifyStatus,
  confirmAmount,
  getMerchants,
  getReadiness,
  parseRetryAfter,
} from "./kavach.ts";

type FetchStub = (url: string, init: RequestInit) => Promise<Response>;
const realFetch = globalThis.fetch;
let calls: Array<{ url: string; init: RequestInit }> = [];

function install(stub: FetchStub) {
  calls = [];
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    calls.push({ url: String(url), init });
    return stub(String(url), init);
  }) as typeof fetch;
}
function json(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}
/** A request that never answers but reacts to cancellation, like a real fetch. */
const hang: FetchStub = (_url, init) =>
  new Promise((_resolve, reject) => {
    init.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
  });

beforeEach(() => {
  const store = new Map<string, string>();
  (globalThis as unknown as { window: unknown }).window = {
    sessionStorage: {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => void store.set(key, value),
    },
    crypto: { randomUUID: () => "11111111-1111-4111-8111-111111111111" },
  };
});
afterEach(() => {
  globalThis.fetch = realFetch;
  delete (globalThis as unknown as { window?: unknown }).window;
});

describe("status classification", () => {
  it("separates the failure kinds the interface must tell apart", () => {
    assert.equal(classifyStatus(404, true), "not_found");
    assert.equal(classifyStatus(409, true), "conflict");
    assert.equal(classifyStatus(413, false), "too_large");
    assert.equal(classifyStatus(415, true), "unsupported_media");
    assert.equal(classifyStatus(422, true), "validation");
    assert.equal(classifyStatus(429, true), "rate_limited");
    assert.equal(classifyStatus(502, true), "provider");
    assert.equal(classifyStatus(504, true), "provider");
    assert.equal(classifyStatus(503, true), "unavailable");
    assert.equal(classifyStatus(500, false), "server");
  });
  it("parses Retry-After seconds and ignores anything else", () => {
    assert.equal(parseRetryAfter("30"), 30);
    assert.equal(parseRetryAfter("0"), null);
    assert.equal(parseRetryAfter("soon"), null);
    assert.equal(parseRetryAfter(null), null);
  });
  it("gives AI operations at least a minute", () => {
    assert.ok(TIMEOUT_AI_MS >= 60_000);
    assert.ok(TIMEOUT_QUICK_MS < TIMEOUT_AI_MS);
  });
});

describe("requests", () => {
  it("sends the session header, JSON content type and the decimal string unchanged", async () => {
    install(async () => json(201, { assessment_id: "a" }));
    const result = await assessPayment({
      analysis_id: "id",
      proposed_payment: { amount: "4999.00", currency: "INR" },
    });
    assert.equal(result.ok, true);
    const headers = new Headers(calls[0].init.headers);
    assert.equal(headers.get("X-Demo-Session-Id"), "11111111-1111-4111-8111-111111111111");
    assert.equal(headers.get("Content-Type"), "application/json");
    assert.equal(JSON.parse(String(calls[0].init.body)).proposed_payment.amount, "4999.00");
  });

  it("does not send a session header for the merchant directory", async () => {
    install(async () => json(200, { merchants: [] }));
    await getMerchants();
    assert.equal(new Headers(calls[0].init.headers).has("X-Demo-Session-Id"), false);
  });

  it("maps an error envelope with Retry-After to a rate_limited failure", async () => {
    install(async () =>
      json(
        429,
        { error: { code: "ai_rate_limited", message: "slow down", details: null, request_id: "r1" } },
        { "Retry-After": "12" },
      ),
    );
    const result = await analyseText("hello");
    assert.equal(result.ok, false);
    if (!result.ok) {
      assert.equal(result.kind, "rate_limited");
      assert.equal(result.retryAfterSeconds, 12);
      assert.equal(result.error.code, "ai_rate_limited");
    }
  });

  it("separates provider failure, unavailable and validation", async () => {
    const envelope = { error: { code: "x", message: "m", details: null, request_id: "r" } };
    for (const [status, kind] of [
      [502, "provider"],
      [504, "provider"],
      [503, "unavailable"],
      [422, "validation"],
      [404, "not_found"],
      [409, "conflict"],
    ] as const) {
      install(async () => json(status, envelope));
      const result = await confirmAmount("id", { action: "confirm", candidate_id: "c1" });
      assert.equal(result.ok, false);
      if (!result.ok) assert.equal(result.kind, kind, String(status));
    }
  });

  it("reports an unexpected body instead of pretending it is a documented error", async () => {
    install(async () => new Response("<html>gateway</html>", { status: 500 }));
    const result = await getMerchants();
    assert.equal(result.ok, false);
    if (!result.ok) {
      assert.equal(result.kind, "server");
      assert.equal(result.error.code, "unexpected_response");
    }
  });

  it("reports a connection failure as network, with no data", async () => {
    install(async () => {
      throw new TypeError("Failed to fetch");
    });
    const result = await getMerchants();
    assert.equal(result.ok, false);
    if (!result.ok) assert.equal(result.kind, "network");
  });
});

describe("time limits and cancellation", () => {
  it("a caller can cancel in flight: aborted, not timeout, and the request is not repeated", async () => {
    install(hang);
    const controller = new AbortController();
    const pending = analyseText("hello", controller.signal);
    setTimeout(() => controller.abort(), 20);
    const result = await pending;
    assert.equal(result.ok, false);
    if (!result.ok) assert.equal(result.kind, "aborted");
    assert.equal(calls.length, 1);
  });

  it("an already cancelled signal sends nothing", async () => {
    install(async () => json(200, {}));
    const controller = new AbortController();
    controller.abort();
    const result = await analyseText("hello", controller.signal);
    assert.equal(result.ok, false);
    assert.equal(calls.length, 0);
  });

  it("times out using fake timers, reports kind timeout and makes exactly one attempt", async (t) => {
    t.mock.timers.enable({ apis: ["setTimeout"] });
    install(hang);
    const pending = analyseText("hello");
    await Promise.resolve();
    t.mock.timers.tick(TIMEOUT_AI_MS - 1);
    t.mock.timers.tick(1);
    const result = await pending;
    assert.equal(result.ok, false);
    if (!result.ok) {
      assert.equal(result.kind, "timeout");
      assert.equal(result.error.code, "client_timeout");
    }
    assert.equal(calls.length, 1, "a timed-out request is never repeated automatically");
  });
});

describe("readiness", () => {
  const body = {
    status: "ready",
    version: "0.1.0",
    modes: { ai_provider: "mock", ai_execution_mode: "mock", persistence: "memory" },
    dependencies: {},
  };
  it("returns the body for 200 and for 503", async () => {
    install(async () => json(200, body));
    assert.equal((await getReadiness())?.status, "ready");
    install(async () => json(503, { ...body, status: "not_ready" }));
    assert.equal((await getReadiness())?.status, "not_ready");
  });
  it("returns null when unreachable or when the answer is not a readiness body", async () => {
    install(async () => {
      throw new TypeError("Failed to fetch");
    });
    assert.equal(await getReadiness(), null);
    install(async () => json(200, { hello: "world" }));
    assert.equal(await getReadiness(), null);
  });
  it("makes one request and sends no session header", async () => {
    install(async () => json(200, body));
    await getReadiness();
    assert.equal(calls.length, 1);
    assert.equal(new Headers(calls[0].init.headers).has("X-Demo-Session-Id"), false);
  });
});
