import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, it } from "node:test";
import {
  ACTION_CODES,
  buildAssessmentView,
  chooseFocus,
  CONFIRMATION_REASONS,
  LIMITATION_CODES,
  OUTCOME_TONE,
  RECIPIENT_REASONS,
  RELATED_REASONS,
  SIGNAL_CODES,
  spokenSummary,
} from "./assessmentView.ts";
import { COPY } from "./copy.ts";
import { formatMoneyDisplay } from "./money.ts";
import { knownBaseline } from "./paymentBaseline.ts";
import type { AnalysisResponse, AssessmentResponse, ConfirmationResponse, Outcome } from "./types";

const EXAMPLES = new URL("../../../docs/examples/payments/", import.meta.url);
const haveExamples = fs.existsSync(EXAMPLES);

function example(name: string): AssessmentResponse {
  const raw = JSON.parse(fs.readFileSync(new URL(`${name}.json`, EXAMPLES), "utf8"));
  return raw.response.body as AssessmentResponse;
}

/** A minimal valid assessment, so each test changes only what it is about. */
function base(overrides: Partial<AssessmentResponse> = {}): AssessmentResponse {
  return {
    assessment_id: "a1",
    analysis_id: "n1",
    created_at: "2026-01-01T00:00:00Z",
    expires_at: "2026-01-02T00:00:00Z",
    outcome: "no_detected_mismatch",
    analysis: { input_type: "text", financial_intent: "payment_request", message_category: "utility_bill", claimed_organisation: null, deadlines: [] },
    amounts: {
      expected: { amount: "499.00", currency: "INR", source: "grounded_text", original_extracted_amount: null },
      proposed: { amount: "499.00", currency: "INR" },
      comparison: { difference: "0.00", direction: "equal", relative_percent: "0.00", exact_match: true, significant: false, related_amount: null },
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
      ai_used: false,
      payment_executed: false,
      verification_performed: false,
      request_id: "r",
    },
    ...overrides,
  };
}

/** Every amount string anywhere in a backend response. The view may only show amounts from this set. */
function amountsIn(value: unknown, found = new Set<string>()): Set<string> {
  if (typeof value === "string" && /^\d+\.\d{2}$/.test(value)) found.add(value);
  else if (Array.isArray(value)) value.forEach((item) => amountsIn(item, found));
  else if (value && typeof value === "object") Object.values(value).forEach((item) => amountsIn(item, found));
  return found;
}

describe("assessment view against the committed backend examples", { skip: !haveExamples && "examples not present" }, () => {
  it("INR 499 vs 4999: strong warning focused on a ₹4,500 overpayment, recipient matches a demo entry", () => {
    const view = buildAssessmentView(example("assess_significant_overpayment"), "en");
    assert.equal(view.outcome, "strong_warning");
    assert.equal(view.tone, "critical");
    assert.equal(view.focus, "overpayment");
    assert.deepEqual(view.difference, { amount: "4500.00", direction: "over" });
    assert.equal(formatMoneyDisplay(view.difference.amount, "INR"), "₹4,500");
    assert.equal(view.baseline?.source, "grounded_text");
    assert.equal(view.recipient.status, "identifier_match");
    assert.equal(view.recipient.severity, null);
    assert.equal(view.canUseBaseline, true);
    assert.deepEqual(view.otherReasons, [], "amount signals are explained by the headline and the comparison");
  });
  it("matching amount, conflicting directory identifiers: recipient conflict first, zero difference is not featured", () => {
    const view = buildAssessmentView(example("assess_recipient_mismatch"), "en");
    assert.equal(view.focus, "recipient_conflict");
    assert.equal(view.difference, null);
    assert.equal(view.comparison?.exact_match, true);
    assert.equal(view.recipient.reason, "identifier_conflict");
    assert.equal(view.recipient.severity, "strong");
    assert.equal(view.recipient.expected?.display_name, "Nilgiri Gas Services");
    assert.equal(view.canUseBaseline, false);
  });
  it("both problems: combined focus, both strong reasons kept, neither repeated in 'also check'", () => {
    const view = buildAssessmentView(example("assess_combined_mismatch"), "en");
    assert.equal(view.focus, "combined");
    assert.ok(view.reasons.some((r) => r.code === "significant_overpayment" && r.severity === "strong"));
    assert.ok(view.reasons.some((r) => r.code === "recipient_mismatch" && r.severity === "strong"));
    assert.deepEqual(view.otherReasons, []);
    assert.equal(view.reasons[0].severity, "strong");
  });
  it("underpayment stays review level (amber), never escalated", () => {
    const view = buildAssessmentView(example("assess_underpayment"), "en");
    assert.equal(view.outcome, "review_required");
    assert.equal(view.tone, "warning");
    assert.equal(view.focus, "underpayment");
    assert.deepEqual(view.difference, { amount: "299.00", direction: "under" });
    assert.ok(view.reasons.every((r) => r.severity !== "strong"));
  });
  it("unknown typed recipient with a matching amount: incomplete recipient comparison, not a conflict", () => {
    const view = buildAssessmentView(example("assess_unknown_recipient"), "en");
    assert.equal(view.focus, "recipient_incomplete");
    assert.equal(view.recipient.status, "unknown");
    assert.equal(view.recipient.reason, "proposed_unlisted");
    assert.equal(view.recipient.proposed?.kind, "unlisted");
  });
  it("screenshot amount: confirmation needed, no comparison, no difference, candidates are the backend's", () => {
    const response = example("assess_confirmation_required");
    const view = buildAssessmentView(response, "en");
    assert.equal(view.focus, "confirmation");
    assert.equal(view.comparison, null);
    assert.equal(view.difference, null);
    assert.equal(view.baseline, null);
    assert.equal(view.confirmation.required, true);
    assert.equal(view.confirmation.reason, "image_amount");
    assert.deepEqual(view.confirmation.candidates, response.confirmation.candidates);
    assert.equal(view.canUseBaseline, false);
  });
  it("competing amounts: every candidate kept, in order, none chosen", () => {
    const view = buildAssessmentView(example("assess_ambiguous_candidates"), "en");
    assert.equal(view.confirmation.reason, "competing_requested_amounts");
    assert.deepEqual(view.confirmation.candidates.map((c) => [c.candidate_id, c.amount]), [["c1", "500.00"], ["c2", "1000.00"]]);
  });
  it("after confirming the screenshot reading: customer_confirmed baseline and ₹10,800", () => {
    const view = buildAssessmentView(example("assess_after_confirmation"), "en");
    assert.equal(view.baseline?.source, "customer_confirmed");
    assert.equal(view.baseline?.originalAmount, null);
    assert.deepEqual(view.difference, { amount: "10800.00", direction: "over" });
  });
  it("a significant correction: the original reading stays visible and the signal keeps review severity", () => {
    const view = buildAssessmentView(example("assess_significant_correction"), "en");
    assert.equal(view.outcome, "review_required");
    assert.equal(view.focus, "correction");
    assert.equal(view.baseline?.source, "customer_corrected");
    assert.equal(view.baseline?.originalAmount, "1200.00");
    assert.deepEqual(view.correction, { original: "1200.00", corrected: "12000.00", direction: "over" });
    assert.equal(view.reasons.find((r) => r.code === "significant_customer_correction")?.severity, "review");
    assert.ok(view.limitations.some((note) => note.code === "customer_corrected_amount"));
  });
  it("completed-payment receipt: no comparison, no invented requested amount", () => {
    const view = buildAssessmentView(example("assess_completed_payment"), "en");
    assert.equal(view.focus, "completed_payment");
    assert.equal(view.baseline, null);
    assert.equal(view.comparison, null);
    assert.equal(view.difference, null);
  });
  it("insufficient information: null comparison is never shown as zero", () => {
    const view = buildAssessmentView(example("assess_insufficient_information"), "en");
    assert.equal(view.focus, "insufficient");
    assert.equal(view.comparison, null);
    assert.equal(view.difference, null);
    assert.equal(view.canUseBaseline, false);
  });
  it("exact match: calm no-mismatch focus", () => {
    const view = buildAssessmentView(example("assess_exact_match"), "en");
    assert.equal(view.focus, "no_mismatch");
    assert.equal(view.tone, "neutral");
    assert.equal(view.difference, null);
  });
  it("Hindi warning: backend notes used when the screen is Hindi, frontend labels when it is English", () => {
    const response = example("assess_hindi_overpayment");
    const hindi = buildAssessmentView(response, "hi");
    assert.equal(hindi.backendTextMatches, true);
    assert.ok(hindi.limitations.every((note) => note.backendText && /[\u0900-\u097F]/.test(note.backendText)));
    const english = buildAssessmentView(response, "en");
    assert.equal(english.backendTextMatches, false);
    assert.ok(english.limitations.every((note) => note.backendText === null));
    assert.deepEqual(english.difference, hindi.difference, "language never changes a figure");
    assert.ok(spokenSummary(response, "hi", "fallback").text.includes(response.warning.body));
    assert.equal(spokenSummary(response, "en", "Review payment").text, "Review payment");
    const prior = { ...response, warning: { ...response.warning, language: "en" as const, body: "English" } };
    assert.deepEqual(spokenSummary(prior, "hi", "राशि जाँचें"), { language: "hi", text: "राशि जाँचें" });
  });
  it("no view built from any example contains an amount the response does not contain", () => {
    for (const name of fs.readdirSync(EXAMPLES)) {
      if (!name.startsWith("assess_")) continue;
      const response = example(name.replace(/\.json$/, ""));
      const allowed = amountsIn(response);
      const view = buildAssessmentView(response, "en");
      const shown = [
        view.difference?.amount,
        view.baseline?.amount,
        view.baseline?.originalAmount,
        view.proposed.amount,
        view.related?.amount,
        ...view.confirmation.candidates.map((c) => c.amount),
      ].filter((value): value is string => typeof value === "string");
      for (const value of shown) assert.ok(allowed.has(value), `${name}: ${value} is not in the response`);
      assert.equal(view.outcome, response.outcome, `${name}: the outcome is the backend's`);
    }
  });
});

describe("focus and severity rules (synthetic responses)", () => {
  it("the tone follows the backend outcome for all five outcomes", () => {
    const outcomes: Outcome[] = ["strong_warning", "review_required", "confirmation_required", "no_detected_mismatch", "insufficient_information"];
    for (const outcome of outcomes) assert.equal(buildAssessmentView(base({ outcome }), "en").tone, OUTCOME_TONE[outcome]);
  });
  it("a review-level name conflict is a recipient conflict, still review (never escalated)", () => {
    const view = buildAssessmentView(
      base({
        outcome: "review_required",
        recipient: { status: "mismatch", reason: "name_conflict", expected: null, proposed: null },
        signals: [{ code: "recipient_mismatch", severity: "review", reason: "name_conflict", details: {} }],
      }),
      "en",
    );
    assert.equal(view.focus, "recipient_conflict");
    assert.equal(view.recipient.severity, "review");
    assert.equal(view.tone, "warning");
  });
  it("a small difference without a significance signal is an ordinary amount difference", () => {
    const view = buildAssessmentView(
      base({
        outcome: "review_required",
        amounts: {
          expected: { amount: "499.00", currency: "INR", source: "grounded_text", original_extracted_amount: null },
          proposed: { amount: "500.00", currency: "INR" },
          comparison: { difference: "1.00", direction: "over", relative_percent: "0.20", exact_match: false, significant: false, related_amount: null },
        },
        signals: [{ code: "amount_mismatch", severity: "review", reason: "amounts_differ", details: {} }],
      }),
      "en",
    );
    assert.equal(view.focus, "amount_difference");
    assert.deepEqual(view.difference, { amount: "1.00", direction: "over" });
  });
  it("related amount is passed through untouched", () => {
    const related = { reason: "proposed_matches_total_due", roles: ["total_due"], amount: "1500.00", currency: "INR", uncertain: false, paid_amount: "1000.00" };
    const view = buildAssessmentView(
      base({
        outcome: "strong_warning",
        amounts: {
          expected: { amount: "500.00", currency: "INR", source: "grounded_text", original_extracted_amount: null },
          proposed: { amount: "1500.00", currency: "INR" },
          comparison: { difference: "1000.00", direction: "over", relative_percent: "200.00", exact_match: false, significant: true, related_amount: related },
        },
        signals: [{ code: "significant_overpayment", severity: "strong", reason: "over_threshold", details: {} }],
      }),
      "en",
    );
    assert.deepEqual(view.related, related);
    assert.equal(chooseFocus(base({ outcome: "strong_warning", signals: [{ code: "significant_overpayment", severity: "strong", reason: "over_threshold", details: {} }] })), "overpayment");
  });
  it("unknown codes are kept as 'other' instead of leaking raw values", () => {
    const view = buildAssessmentView(
      base({
        outcome: "review_required",
        recipient: { status: "not_comparable", reason: "something_new", expected: null, proposed: null },
        signals: [{ code: "brand_new_signal", severity: "review", reason: "x", details: {} }],
        limitations: ["brand_new_limit"],
        recommended_actions: ["brand_new_action"] as unknown as AssessmentResponse["recommended_actions"],
      }),
      "en",
    );
    assert.equal(view.recipient.reason, "not_evaluated");
    assert.equal(view.reasons[0].code, "other");
    assert.equal(view.limitations[0].code, "other");
    assert.equal(view.actions[0].code, "other");
    assert.equal(view.otherReasons[0].code, "other", "an unknown review signal is still shown");
  });
  it("signals are ordered strongest first, backend order kept within a severity", () => {
    const view = buildAssessmentView(
      base({
        outcome: "strong_warning",
        signals: [
          { code: "urgency_present", severity: "info", reason: "u", details: {} },
          { code: "amount_mismatch", severity: "review", reason: "a", details: {} },
          { code: "significant_overpayment", severity: "strong", reason: "o", details: {} },
          { code: "completed_payment_context", severity: "review", reason: "c", details: {} },
        ],
      }),
      "en",
    );
    assert.deepEqual(view.reasons.map((r) => r.code), ["significant_overpayment", "amount_mismatch", "completed_payment_context", "urgency_present"]);
    assert.deepEqual(view.otherReasons.map((r) => r.code), ["completed_payment_context"], "info signals stay in the details");
  });
});

describe("baseline known before an assessment", () => {
  function analysis(overrides: Partial<AnalysisResponse["result"]> = {}, inputType: "text" | "image" = "text"): AnalysisResponse {
    return {
      analysis_id: "n1",
      input_type: inputType,
      status: "completed",
      created_at: "2026-01-01T00:00:00Z",
      expires_at: "2026-01-02T00:00:00Z",
      result: {
        detected_language: "en", financial_intent: "payment_request", message_category: "utility_bill", claimed_organisation: null,
        claimed_recipient: null, payment_purpose: null, requested_amount: { amount: "499.00", currency: "INR" },
        requested_amount_grounding: "grounded", amount_ambiguity: false, amounts: [], deadlines: [], urgency_indicators: [],
        evidence: [], observed_facts: [], inferred_concerns: [], missing_information: [], ambiguity_indicators: [],
        explanation: "", suggested_next_steps: [], ...overrides,
      },
      meta: { provider: "mock", execution_mode: "mock", model: null, prompt_version: "v1", schema_version: "1", external_ai_processing: false, persistence: "ephemeral", verification_performed: false, request_id: "r" },
    };
  }
  const confirmation = (source: "customer_confirmed" | "customer_corrected", amount: string, original: string | null): ConfirmationResponse => ({
    confirmation_id: "k1", analysis_id: "n1", state: source, revision: 1, candidate_id: source === "customer_confirmed" ? "c1" : null,
    expected_amount: { amount, currency: "INR", source, original_extracted_amount: original }, differs_from_extracted: source === "customer_corrected",
    created_at: "", expires_at: "", notice: "", meta: { request_id: "r", payment_executed: false, verification_performed: false },
  });
  it("a grounded text amount is a settled baseline", () => {
    assert.deepEqual(knownBaseline(analysis(), null), { kind: "settled", baseline: { amount: "499.00", currency: "INR", source: "grounded_text", originalAmount: null } });
  });
  it("a screenshot reading is not a baseline until confirmed", () => {
    const state = knownBaseline(analysis({ requested_amount_grounding: "not_checkable", requested_amount: { amount: "1200.00", currency: "INR" } }, "image"), null);
    assert.deepEqual(state, { kind: "needs_confirmation", readAmount: "1200.00", currency: "INR" });
  });
  it("competing amounts give no amount at all (never the first, last or largest)", () => {
    const state = knownBaseline(analysis({ amount_ambiguity: true, requested_amount: null, requested_amount_grounding: null }), null);
    assert.deepEqual(state, { kind: "needs_confirmation", readAmount: null, currency: null });
  });
  it("a confirmation wins, and a correction keeps the original reading", () => {
    const image = analysis({ requested_amount_grounding: "not_checkable", requested_amount: { amount: "1200.00", currency: "INR" } }, "image");
    assert.deepEqual(knownBaseline(image, confirmation("customer_corrected", "1250.00", "1200.00")), {
      kind: "settled",
      baseline: { amount: "1250.00", currency: "INR", source: "customer_corrected", originalAmount: "1200.00" },
    });
    assert.equal(knownBaseline(image, confirmation("customer_confirmed", "1200.00", null)).kind, "settled");
  });
  it("a confirmation for another analysis is ignored", () => {
    const other = { ...confirmation("customer_confirmed", "9.00", null), analysis_id: "other" };
    assert.equal(knownBaseline(analysis(), other).kind, "settled");
    assert.equal((knownBaseline(analysis(), other) as { baseline: { amount: string } }).baseline.amount, "499.00");
  });
  it("no amount in the request gives no baseline", () => {
    assert.deepEqual(knownBaseline(analysis({ requested_amount: null, requested_amount_grounding: null }), null), { kind: "none" });
  });
});

describe("English and Hindi labels for payment codes", () => {
  const DEVANAGARI = /[\u0900-\u097F]/;
  it("every signal, recipient reason, related reason, limitation and confirmation reason has a label in both languages", () => {
    for (const language of ["en", "hi"] as const) {
      const r = COPY[language].result;
      for (const code of SIGNAL_CODES) assert.ok(r.signal[code], `${language} signal ${code}`);
      for (const code of RECIPIENT_REASONS) assert.ok(r.recipientReason[code], `${language} reason ${code}`);
      for (const code of RELATED_REASONS) assert.ok(r.related[code]("₹1", "₹2"), `${language} related ${code}`);
      for (const code of LIMITATION_CODES) assert.ok(r.limitation[code], `${language} limitation ${code}`);
      for (const code of CONFIRMATION_REASONS) {
        const text = code === "image_amount" ? r.confirm.reason.image_amount("₹1") : r.confirm.reason[code];
        assert.ok(text, `${language} confirmation ${code}`);
      }
      assert.ok(ACTION_CODES.length > 0);
    }
  });
  it("both languages have exactly the same keys in checkout and result", () => {
    const keys = (value: unknown, prefix = ""): string[] =>
      value && typeof value === "object"
        ? Object.entries(value).flatMap(([key, inner]) => [`${prefix}${key}`, ...keys(inner, `${prefix}${key}.`)])
        : [];
    assert.deepEqual(keys(COPY.hi.checkout).sort(), keys(COPY.en.checkout).sort());
    assert.deepEqual(keys(COPY.hi.result).sort(), keys(COPY.en.result).sort());
  });
  it("Hindi result labels are in Devanagari", () => {
    for (const code of SIGNAL_CODES) assert.match(COPY.hi.result.signal[code], DEVANAGARI);
    assert.match(COPY.hi.result.headline.overpayment("₹4,500"), DEVANAGARI);
  });
  it("figures are inserted unchanged in both languages", () => {
    for (const language of ["en", "hi"] as const) {
      assert.ok(COPY[language].result.headline.overpayment("₹4,500").includes("₹4,500"));
      assert.ok(COPY[language].result.related.proposed_matches_total_due("₹1,500", "₹500").includes("₹1,500"));
      assert.ok(COPY[language].result.related.proposed_matches_total_due("₹1,500", "₹500").includes("₹500"));
    }
  });
  it("no payment label claims safety, verification, fraud, blocking or money moved", () => {
    const banned =
      /\b(safe to pay|payment verified|merchant verified|verified merchant|protected payment|transaction successful|fraud[- ]free|fraud detected|scam confirmed|payment blocked|money saved|money recovered|pay now|send money|transfer funds|complete payment|confirm transaction)\b/i;
    const text = JSON.stringify({ checkout: COPY.en.checkout, result: COPY.en.result }, (_key, value) =>
      typeof value === "function" ? value("₹1", "₹2") : value,
    );
    assert.doesNotMatch(text, banned);
    for (const sentence of text.split(/[."]/)) {
      if (/\b(not|no|cannot|does not|never|nothing)\b/i.test(sentence)) continue;
      assert.doesNotMatch(sentence, /\b(verified|genuine|authenticated|guaranteed)\b/i, sentence);
    }
  });
  it("the strongest recipient claim is the synthetic directory match", () => {
    assert.equal(COPY.en.result.recipientStatus.identifier_match, "Matches a synthetic demo directory entry");
  });
});
