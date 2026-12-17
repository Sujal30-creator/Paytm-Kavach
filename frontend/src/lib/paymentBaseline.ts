import { buildAnalysisView } from "./analysisView.ts";
import type { AmountSource, AnalysisResponse, ConfirmationResponse } from "./types";

/**
 * The amount a payment will be compared with, as far as the browser already knows it, before any assessment.
 *
 * - After the customer confirmed or corrected an amount, it is the backend's `expected_amount` from that
 *   confirmation, with the backend's source.
 * - Otherwise only a requested amount found in the text of a message counts (the same rule the backend uses for
 *   `grounded_text`). A screenshot reading, an amount in words or competing amounts are never a baseline here: they
 *   need the customer's confirmation first, through the backend.
 *
 * Nothing is chosen or computed: the value is copied from a backend response or it is null.
 */
export interface KnownBaseline {
  amount: string;
  currency: string | null;
  source: Exclude<AmountSource, "ai_extracted">;
  originalAmount: string | null;
}

export type BaselineState =
  | { kind: "settled"; baseline: KnownBaseline }
  | { kind: "needs_confirmation"; readAmount: string | null; currency: string | null }
  | { kind: "none" };

export function knownBaseline(analysis: AnalysisResponse, confirmation: ConfirmationResponse | null): BaselineState {
  if (confirmation && confirmation.analysis_id === analysis.analysis_id) {
    const expected = confirmation.expected_amount;
    if (expected.source === "customer_confirmed" || expected.source === "customer_corrected") {
      return {
        kind: "settled",
        baseline: {
          amount: expected.amount,
          currency: expected.currency,
          source: expected.source,
          originalAmount: expected.source === "customer_corrected" ? expected.original_extracted_amount : null,
        },
      };
    }
  }
  const view = buildAnalysisView(analysis);
  if (view.amountSituation === "grounded" && view.requestedAmount && analysis.input_type === "text") {
    return {
      kind: "settled",
      baseline: {
        amount: view.requestedAmount.amount,
        currency: view.requestedAmount.currency,
        source: "grounded_text",
        originalAmount: null,
      },
    };
  }
  if (view.needsConfirmation) {
    return {
      kind: "needs_confirmation",
      readAmount: view.requestedAmount?.amount ?? null,
      currency: view.requestedAmount?.currency ?? null,
    };
  }
  return { kind: "none" };
}
