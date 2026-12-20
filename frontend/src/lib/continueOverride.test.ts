import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { buildAssessmentView } from "./assessmentView.ts";
import { buildContinueOverridePrompt, createOverrideEvent } from "./continueOverride.ts";
import type { PaymentAnomalyResponse } from "./anomalyTypes.ts";
import type { AssessmentResponse } from "./types.ts";
import { buildUnifiedView, type CheckResult } from "./unifiedAssessmentView.ts";

const META = { ai_used: false, payment_executed: false, verification_performed: false, request_id: "r1" } as const;

function baseAssessment(overrides: Partial<AssessmentResponse> = {}): AssessmentResponse {
  return {
    assessment_id: "a1",
    analysis_id: "n1",
    created_at: "2026-01-01T00:00:00Z",
    expires_at: "2026-01-02T00:00:00Z",
    outcome: "no_detected_mismatch",
    analysis: {
      input_type: "text",
      financial_intent: "payment_request",
      message_category: "utility_bill",
      claimed_organisation: "Sunrise Power Ltd",
      deadlines: [],
    },
    amounts: {
      expected: { amount: "1200.00", currency: "INR", source: "grounded_text", original_extracted_amount: null },
      proposed: { amount: "1200.00", currency: "INR" },
      comparison: {
        difference: "0.00",
        direction: "equal",
        relative_percent: "0.00",
        exact_match: true,
        significant: false,
        related_amount: null,
      },
    },
    recipient: { status: "identifier_match", reason: "directory_identifier_match", expected: null, proposed: null },
    confirmation: { state: "not_needed", confirmation_id: null, revision: null, candidates: [] },
    signals: [],
    warning: { headline: "H", body: "B", language: "en", template_version: "1", limitation_notes: [], action_labels: [] },
    recommended_actions: [],
    limitations: [],
    meta: {
      directory_version: "1",
      directory_synthetic: true,
      thresholds: { significant_percent: "10", significant_min_amount: "10.00" },
      schema_version: "1",
      ...META,
    },
    ...overrides,
  };
}

const NOT_RUN: CheckResult<never> = { status: "not_applicable", data: null };

describe("continue anyway override prompt & logging", () => {
  it("restates the exact ₹1,200 vs ₹510 (2.35x) anomaly and requires checkbox acknowledgement", () => {
    const view = buildAssessmentView(baseAssessment(), "en");
    const anomaly: CheckResult<PaymentAnomalyResponse> = {
      status: "completed",
      data: {
        profile_id: "household_customer",
        profile_name: "Household customer",
        proposed_amount: "1200.00",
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
          ratio_to_median: "2.35",
        },
        indicators: [],
        features_evaluated: [],
        headline: "Unusual payment",
        body: "Differs from baseline.",
        guidance: "Check bill.",
        language: "en",
        meta: { synthetic_history: true, ...META },
      },
    };
    const unified = buildUnifiedView({
      view,
      message: NOT_RUN,
      anomaly,
      impersonation: NOT_RUN,
      intent: NOT_RUN,
    });
    const prompt = buildContinueOverridePrompt(view, unified, "en");

    assert.equal(prompt.requiresAcknowledgement, true);
    assert.equal(prompt.severity, "important");
    assert.equal(prompt.reason, "amount_unusual");
    assert.ok(prompt.description.includes("₹1,200"));
    assert.ok(prompt.description.includes("₹510"));
    assert.ok(prompt.description.includes("2.35"));
    assert.equal(prompt.goBackLabel, "Go back and check");
    assert.equal(prompt.proceedLabel, "Continue with ₹1,200");
    assert.ok(prompt.checkboxLabel.includes("biller's app"));
    assert.ok(prompt.controlNote.includes("You remain in control"));

    const evt = createOverrideEvent(prompt, view, unified);
    assert.equal(evt.event, "warning_override");
    assert.equal(evt.reason, "amount_unusual");
    assert.equal(evt.amount, "1200.00");
    assert.equal(evt.severity, "important");
    assert.ok(evt.timestamp.length > 10);
  });

  it("scales friction down for minor (Worth checking / review) flags without requiring checkbox", () => {
    const view = buildAssessmentView(baseAssessment(), "en");
    const minorAnomaly: CheckResult<PaymentAnomalyResponse> = {
      status: "completed",
      data: {
        profile_id: "household_customer",
        profile_name: "Household customer",
        proposed_amount: "1200.00",
        currency: "INR",
        category: "electricity",
        merchant_id: "mch_sunrise_power",
        status: "evaluated",
        concern_level: "MEDIUM",
        method: "statistical_baseline",
        isolation_forest_used: false,
        baseline: {
          scope: "category",
          sample_count: 4,
          min_amount: "500.00",
          max_amount: "900.00",
          median_amount: "700.00",
          mad_amount: "100.00",
          ratio_to_median: "1.71",
        },
        indicators: [],
        features_evaluated: [],
        headline: "Slightly higher payment",
        body: "Higher than median.",
        guidance: "Check bill.",
        language: "en",
        meta: { synthetic_history: true, ...META },
      },
    };
    const unified = buildUnifiedView({
      view,
      message: NOT_RUN,
      anomaly: minorAnomaly,
      impersonation: NOT_RUN,
      intent: NOT_RUN,
    });
    const prompt = buildContinueOverridePrompt(view, unified, "en");
    assert.equal(prompt.severity, "minor");
    assert.equal(prompt.requiresAcknowledgement, false);
  });

  it("never uses forbidden safety or verification claims in EN or HI override prompts", () => {
    const view = buildAssessmentView(baseAssessment(), "en");
    const unified = buildUnifiedView({
      view,
      message: NOT_RUN,
      anomaly: NOT_RUN,
      impersonation: {
        status: "completed",
        data: {
          status: "lookalike_detected",
          concern_level: "HIGH",
          expected_recipient: "Sunrise Power Ltd",
          selected_recipient: "Sunrlse Power Ltd",
          matched_reference: "Sunrise Power Ltd",
          techniques_triggered: ["levenshtein_close"],
          levenshtein_edits: 1,
          headline: "Possible lookalike recipient",
          body: "Similar spelling.",
          guidance: "Check handle.",
          language: "en",
          meta: META,
        },
      },
      intent: NOT_RUN,
    });

    for (const lang of ["en", "hi"] as const) {
      const prompt = buildContinueOverridePrompt(view, unified, lang);
      const serialized = JSON.stringify(prompt);
      for (const forbidden of ["verified", "guaranteed", "genuine", "authentic", "safe"]) {
        assert.equal(new RegExp(`\\b${forbidden}\\b`, "i").test(serialized), false, `${lang}:${forbidden}`);
      }
    }
  });
});
