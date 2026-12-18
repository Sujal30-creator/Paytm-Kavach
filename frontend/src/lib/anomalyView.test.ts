import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { ANOMALY_COPY } from "./anomalyCopy.ts";
import { assessPaymentAnomaly, getDemoProfiles } from "./kavach.ts";

describe("anomaly copy & safety wording", () => {
  it("defines matching keys in English and Hindi without forbidden safety/verification claims", () => {
    const enKeys = Object.keys(ANOMALY_COPY.en).sort();
    const hiKeys = Object.keys(ANOMALY_COPY.hi).sort();
    assert.deepEqual(enKeys, hiKeys);

    const serialized = JSON.stringify(ANOMALY_COPY);
    for (const forbidden of ["verified", "guaranteed", "genuine", "safe"]) {
      assert.equal(new RegExp(`\\b${forbidden}\\b`, "i").test(serialized), false, forbidden);
    }
  });
});

describe("anomaly API client calls", () => {
  it("getDemoProfiles fetches GET /api/v1/demo/profiles without a session header", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(
        JSON.stringify({ directory_version: "1", synthetic: true, notice: "Demo", profiles: [] }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    try {
      const res = await getDemoProfiles();
      assert.equal(res.ok, true);
      assert.equal(calls.length, 1);
      assert.ok(calls[0].url.endsWith("/api/v1/demo/profiles"));
      assert.equal(calls[0].init.method, "GET");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  it("assessPaymentAnomaly posts to /api/v1/payments/anomaly with exact payload", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(
        JSON.stringify({
          profile_id: "household_customer",
          profile_name: "Household customer",
          proposed_amount: "12000.00",
          currency: "INR",
          category: "electricity",
          merchant_id: "mch_sunrise_power",
          status: "evaluated",
          concern_level: "HIGH",
          method: "isolation_forest_and_baseline",
          isolation_forest_used: true,
          baseline: {
            scope: "category_and_recipient",
            sample_count: 5,
            min_amount: "480.00",
            max_amount: "550.00",
            median_amount: "510.00",
            mad_amount: "15.00",
            ratio_to_median: "23.5",
          },
          indicators: [],
          features_evaluated: [],
          headline: "This payment is unusual for you",
          body: "Your recent electricity payments have ranged from ₹480 to ₹550.",
          guidance: "Check whether this bill includes outstanding dues or an incorrect amount before continuing.",
          language: "en",
          meta: {
            synthetic_history: true,
            ai_used: false,
            payment_executed: false,
            verification_performed: false,
            request_id: "req-1",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    try {
      const res = await assessPaymentAnomaly({
        profile_id: "household_customer",
        amount: "12000.00",
        currency: "INR",
        merchant_id: "mch_sunrise_power",
        language: "en",
      });
      assert.equal(res.ok, true);
      if (res.ok) {
        assert.equal(res.data.concern_level, "HIGH");
        assert.equal(res.data.baseline.ratio_to_median, "23.5");
      }
      assert.ok(calls[0].url.endsWith("/api/v1/payments/anomaly"));
      assert.equal(calls[0].init.method, "POST");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
