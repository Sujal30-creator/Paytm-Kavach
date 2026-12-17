import type { ApiResult } from "./kavach.ts";

/**
 * What the payment screens do with a failed request. Nothing here retries anything: every outcome is a message
 * plus, at most, a change of screen. The backend error code wins over the HTTP status when both are known.
 */

export type PaymentOperation = "assess" | "confirm" | "analyse" | "directory";

export type PaymentErrorMessage =
  | "staleConfirmation"
  | "invalidCandidate"
  | "unsupportedCurrency"
  | "confirmationNotApplicable"
  | "invalidSession"
  | "expired"
  | "assessmentNotFound"
  | "assessTimeout"
  | "confirmTimeout"
  | "timeout"
  | "unavailable"
  | "serviceBusy"
  | "rateLimited"
  | "invalid"
  | "large"
  | "unsupportedType"
  | "imageInvalid"
  | "provider"
  | "unexpected";

/**
 * - stay: keep the current screen and everything typed.
 * - to_request: the analysis is gone (expired, another session, backend restarted). Start from the request again.
 * - to_confirmation: the pinned confirmation was replaced. Show the amount choices again. Never retry unpinned.
 * - to_checkout: go back to the payment form (the candidate list is out of date).
 * - none: the request was cancelled on purpose. Show nothing.
 */
export type PaymentErrorEffect = "stay" | "to_request" | "to_confirmation" | "to_checkout" | "none";

export interface PaymentErrorPlan {
  message: PaymentErrorMessage | null;
  effect: PaymentErrorEffect;
  /** Seconds to keep the button disabled, from Retry-After. */
  waitSeconds: number | null;
  /** The backend may have been unreachable. The app may re-check readiness once. */
  backendTrouble: boolean;
  /** The request may or may not have reached the server. Said honestly to the customer. */
  outcomeUnknown: boolean;
}

type Failure = Extract<ApiResult<unknown>, { ok: false }>;

const plan = (message: PaymentErrorMessage | null, effect: PaymentErrorEffect, extra: Partial<PaymentErrorPlan> = {}) => ({
  message,
  effect,
  waitSeconds: null,
  backendTrouble: false,
  outcomeUnknown: false,
  ...extra,
});

export function planPaymentError(failure: Failure, operation: PaymentOperation): PaymentErrorPlan {
  const code = failure.error.code;
  if (failure.kind === "aborted") return plan(null, "none");
  switch (code) {
    case "stale_confirmation":
      return plan("staleConfirmation", "to_confirmation");
    case "invalid_candidate":
      return plan("invalidCandidate", "to_checkout");
    case "unsupported_currency":
      return plan("unsupportedCurrency", "stay");
    case "invalid_image":
      // The server could not read the image (corrupt, or over its limits): say what to choose instead.
      return plan("imageInvalid", "stay");
    case "confirmation_not_applicable":
      return plan("confirmationNotApplicable", "stay");
    case "invalid_session":
      return plan("invalidSession", "to_request");
    case "analysis_not_found":
      return plan("expired", "to_request");
    case "assessment_not_found":
      return plan("assessmentNotFound", "stay");
    case "service_busy":
    case "database_unavailable":
      return plan("serviceBusy", "stay", { waitSeconds: failure.retryAfterSeconds, backendTrouble: true });
    default:
      break;
  }
  switch (failure.kind) {
    case "timeout":
      // A mutation that timed out may still have been applied on the server. Say so, and repeat nothing.
      if (operation === "assess") return plan("assessTimeout", "stay", { outcomeUnknown: true });
      if (operation === "confirm") return plan("confirmTimeout", "stay", { outcomeUnknown: true });
      return plan("timeout", "stay");
    case "not_found":
      return plan("expired", "to_request");
    case "conflict":
      return plan("staleConfirmation", "to_confirmation");
    case "rate_limited":
      return plan("rateLimited", "stay", { waitSeconds: failure.retryAfterSeconds });
    case "network":
    case "unavailable":
      return plan("unavailable", "stay", { waitSeconds: failure.retryAfterSeconds, backendTrouble: true });
    case "validation":
      return plan("invalid", "stay");
    case "too_large":
      return plan("large", "stay");
    case "unsupported_media":
      return plan("unsupportedType", "stay");
    case "provider":
      return plan("provider", "stay");
    default:
      return plan("unexpected", "stay");
  }
}
