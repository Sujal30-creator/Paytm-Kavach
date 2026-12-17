import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { ApiResult, ErrorKind } from "./kavach.ts";
import { planPaymentError } from "./paymentErrors.ts";
import { createRunTracker } from "./requestRun.ts";

function failure(kind: ErrorKind, code: string, status = 422, retryAfterSeconds: number | null = null) {
  return { ok: false, status, kind, retryAfterSeconds, error: { code, message: "m", details: null, request_id: "r" } } as Extract<
    ApiResult<unknown>,
    { ok: false }
  >;
}

describe("payment error handling (no automatic retries)", () => {
  it("stale_confirmation brings back the amount choices and is never retried unpinned", () => {
    assert.deepEqual(planPaymentError(failure("conflict", "stale_confirmation", 409), "assess"), {
      message: "staleConfirmation",
      effect: "to_confirmation",
      waitSeconds: null,
      backendTrouble: false,
      outcomeUnknown: false,
    });
  });
  it("invalid_candidate returns to the payment form to load fresh choices", () => {
    assert.equal(planPaymentError(failure("validation", "invalid_candidate"), "confirm").effect, "to_checkout");
  });
  it("unsupported_currency and confirmation_not_applicable keep the screen", () => {
    assert.deepEqual(
      [planPaymentError(failure("validation", "unsupported_currency"), "assess"), planPaymentError(failure("validation", "confirmation_not_applicable"), "confirm")].map((p) => [p.message, p.effect]),
      [["unsupportedCurrency", "stay"], ["confirmationNotApplicable", "stay"]],
    );
  });
  it("analysis_not_found and invalid_session send the customer back to the request", () => {
    assert.equal(planPaymentError(failure("not_found", "analysis_not_found", 404), "assess").effect, "to_request");
    assert.equal(planPaymentError(failure("validation", "invalid_session"), "assess").effect, "to_request");
  });
  it("assessment_not_found keeps the screen and says so", () => {
    assert.equal(planPaymentError(failure("not_found", "assessment_not_found", 404), "assess").message, "assessmentNotFound");
  });
  it("a timed-out mutation is reported as an unknown outcome, never retried", () => {
    const assess = planPaymentError(failure("timeout", "timeout", 0), "assess");
    const confirm = planPaymentError(failure("timeout", "timeout", 0), "confirm");
    assert.equal(assess.message, "assessTimeout");
    assert.equal(assess.outcomeUnknown, true);
    assert.equal(confirm.message, "confirmTimeout");
    assert.equal(confirm.effect, "stay");
  });
  it("busy or unavailable storage honours Retry-After and asks the app to re-check readiness", () => {
    const plan = planPaymentError(failure("unavailable", "database_unavailable", 503, 7), "assess");
    assert.equal(plan.waitSeconds, 7);
    assert.equal(plan.backendTrouble, true);
    assert.equal(planPaymentError(failure("rate_limited", "rate_limited", 429, 3), "assess").waitSeconds, 3);
  });
  it("a cancelled request shows nothing", () => {
    assert.deepEqual(planPaymentError(failure("aborted", "aborted", 0), "assess").effect, "none");
  });
  it("network failures keep everything typed", () => {
    const plan = planPaymentError(failure("network", "network_error", 0), "assess");
    assert.equal(plan.effect, "stay");
    assert.equal(plan.message, "unavailable");
  });
});

describe("one request at a time and no late results", () => {
  it("a newer request makes the older answer obsolete", () => {
    const runs = createRunTracker();
    const first = runs.begin();
    const second = runs.begin();
    assert.equal(runs.isCurrent(first.id), false);
    assert.equal(first.signal.aborted, true);
    assert.equal(runs.isCurrent(second.id), true);
  });
  it("leaving the journey cancels the pending confirmation or assessment", () => {
    const runs = createRunTracker();
    const pending = runs.begin();
    runs.cancel();
    assert.equal(pending.signal.aborted, true);
    assert.equal(runs.isCurrent(pending.id), false);
  });
});

describe("a server-rejected image", () => {
  it("invalid_image (422) tells the customer which images are accepted, not a generic message", async () => {
    const body = JSON.parse((await import("node:fs")).readFileSync(new URL("../../../docs/examples/errors/invalid_image.json", import.meta.url), "utf8"));
    const failure = { ok: false as const, status: 422, kind: "validation" as ErrorKind, retryAfterSeconds: null, error: body.error };
    const result = planPaymentError(failure as Extract<ApiResult<unknown>, { ok: false }>, "analyse");
    assert.equal(result.message, "imageInvalid");
    assert.equal(result.effect, "stay");
  });
});
