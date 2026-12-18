import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { checkPaymentIntent, checkRecipientImpersonation } from "./kavach.ts";
import { PROTECTION_CHECK_COPY } from "./protectionCheckCopy.ts";

describe("protection checks copy & safety wording", () => {
  it("defines matching EN and HI keys without forbidden safety/verification words", () => {
    const enKeys = Object.keys(PROTECTION_CHECK_COPY.en).sort();
    const hiKeys = Object.keys(PROTECTION_CHECK_COPY.hi).sort();
    assert.deepEqual(enKeys, hiKeys);

    const serialized = JSON.stringify(PROTECTION_CHECK_COPY);
    for (const forbidden of ["verified", "guaranteed", "genuine", "safe"]) {
      assert.equal(new RegExp(`\\b${forbidden}\\b`, "i").test(serialized), false, forbidden);
    }
  });
});

describe("protection checks API client", () => {
  it("checkRecipientImpersonation posts to /api/v1/payments/impersonation-check", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(
        JSON.stringify({
          status: "lookalike_detected",
          concern_level: "HIGH",
          expected_recipient: "Sunrise Power Ltd",
          selected_recipient: "Sunrlse Power Ltd",
          matched_reference: "Sunrise Power Ltd",
          techniques_triggered: ["levenshtein_near_match"],
          levenshtein_edits: 1,
          headline: "Possible lookalike recipient",
          body: "Visually similar spelling.",
          guidance: "Verify independently.",
          language: "en",
          meta: {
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
      const res = await checkRecipientImpersonation({
        selected_recipient: "Sunrlse Power Ltd",
        expected_recipient: "Sunrise Power Ltd",
        language: "en",
      });
      assert.equal(res.ok, true);
      assert.equal(calls.length, 1);
      assert.ok(calls[0].url.endsWith("/api/v1/payments/impersonation-check"));
      assert.equal(calls[0].init.method, "POST");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });

  it("checkPaymentIntent posts to /api/v1/payments/intent-check", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(
        JSON.stringify({
          detected_intent: "REFUND",
          expected_direction: "CREDIT",
          proposed_direction: "DEBIT",
          intent_mismatch: "mismatch",
          concern_level: "HIGH",
          amount: "2000.00",
          currency: "INR",
          expected_action_label: "Receive ₹2,000.00",
          proposed_action_label: "Pay ₹2,000.00",
          headline: "You expected to receive money",
          body: "This action would authorise an outgoing payment.",
          guidance: "Review this request carefully before continuing.",
          language: "en",
          meta: {
            ai_used: false,
            payment_executed: false,
            verification_performed: false,
            request_id: "req-2",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    try {
      const res = await checkPaymentIntent({
        message_text: "Refund ₹2,000 approved",
        amount: "2000.00",
        simulated_action: "approve_collect_debit",
        language: "en",
      });
      assert.equal(res.ok, true);
      assert.equal(calls.length, 1);
      assert.ok(calls[0].url.endsWith("/api/v1/payments/intent-check"));
      assert.equal(calls[0].init.method, "POST");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
