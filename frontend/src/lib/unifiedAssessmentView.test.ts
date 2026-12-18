import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { buildAssessmentView } from "./assessmentView.ts";
import type { PaymentAnomalyResponse } from "./anomalyTypes";
import type { ImpersonationCheckResponse, IntentCheckResponse } from "./protectionCheckTypes";
import type { AssessmentResponse, ScamAnalysis, SemanticPatternMatch } from "./types";
import {
  buildUnifiedView,
  duplicatePatternIds,
  type CheckResult,
  type MessageChecks,
  type UnifiedInput,
} from "./unifiedAssessmentView.ts";

const META = { ai_used: false, payment_executed: false, verification_performed: false, request_id: "r" } as const;

function assessment(overrides: Partial<AssessmentResponse> = {}): AssessmentResponse {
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
      ...META,
    },
    ...overrides,
  };
}

const strongOverpayment = () =>
  assessment({
    outcome: "strong_warning",
    amounts: {
      expected: { amount: "499.00", currency: "INR", source: "grounded_text", original_extracted_amount: null },
      proposed: { amount: "4999.00", currency: "INR" },
      comparison: { difference: "4500.00", direction: "over", relative_percent: "901.80", exact_match: false, significant: true, related_amount: null },
    },
    signals: [{ code: "significant_overpayment", severity: "strong", reason: "over", details: {} }],
  });

const insufficient = () =>
  assessment({
    outcome: "insufficient_information",
    amounts: { expected: null, proposed: { amount: "2000.00", currency: "INR" }, comparison: null },
    signals: [{ code: "insufficient_payment_context", severity: "review", reason: "no_requested_amount", details: {} }],
  });

const confirmation = () =>
  assessment({
    outcome: "confirmation_required",
    amounts: { expected: null, proposed: { amount: "12000.00", currency: "INR" }, comparison: null },
    confirmation: { state: "required", confirmation_id: null, revision: null, candidates: [] },
  });

const done = <T,>(data: T): CheckResult<T> => ({ status: "completed", data });
const na = <T,>(): CheckResult<T> => ({ status: "not_applicable", data: null });
const unavailable = <T,>(): CheckResult<T> => ({ status: "unavailable", data: null });

function intent(mismatch: "mismatch" | "consistent", level: "HIGH" | "NONE" = "HIGH"): IntentCheckResponse {
  return {
    detected_intent: mismatch === "mismatch" ? "REFUND" : "PAY",
    expected_direction: mismatch === "mismatch" ? "CREDIT" : "DEBIT",
    proposed_direction: "DEBIT",
    intent_mismatch: mismatch,
    concern_level: level,
    amount: "2000.00",
    currency: "INR",
    expected_action_label: "Receive ₹2,000",
    proposed_action_label: "Pay ₹2,000",
    headline: "h",
    body: "b",
    guidance: "g",
    language: "en",
    meta: META,
  };
}

function lookalike(level: "HIGH" | "NONE" = "HIGH"): ImpersonationCheckResponse {
  return {
    status: level === "NONE" ? "no_lookalike_detected" : "lookalike_detected",
    concern_level: level,
    expected_recipient: "Sunrise Power Ltd",
    selected_recipient: "Sunrlse Power Ltd",
    matched_reference: level === "NONE" ? null : "Sunrise Power Ltd",
    techniques_triggered: [],
    levenshtein_edits: 1,
    headline: "h",
    body: "b",
    guidance: "g",
    language: "en",
    meta: META,
  };
}

function anomaly(level: "HIGH" | "NONE" = "HIGH"): PaymentAnomalyResponse {
  return {
    profile_id: "household_customer",
    profile_name: "Household customer",
    proposed_amount: "12000.00",
    currency: "INR",
    category: "electricity",
    merchant_id: "mch_sunrise_power",
    status: "evaluated",
    concern_level: level,
    method: "isolation_forest_and_baseline",
    isolation_forest_used: true,
    baseline: { scope: "category_and_recipient", sample_count: 5, min_amount: "480.00", max_amount: "550.00", median_amount: "510.00", mad_amount: "15.00", ratio_to_median: "23.53" },
    indicators: [],
    features_evaluated: [],
    headline: "h",
    body: "b",
    guidance: "g",
    language: "en",
    meta: { synthetic_history: true, ...META },
  };
}

const scamHigh: ScamAnalysis = {
  concern_level: "HIGH",
  signals: [
    { kind: "scam_category", label: "electricity_disconnection", strength: "high", matched_evidence: ["disconnected"] },
    { kind: "manipulation", label: "URGENCY", strength: "low", matched_evidence: ["URGENT"] },
    { kind: "manipulation", label: "THREAT", strength: "high", matched_evidence: ["disconnected", "Pay today"] },
  ],
  recommended_action: "Check the status of your account.",
};
const pattern: SemanticPatternMatch = {
  pattern_id: "electricity_disconnection_scare",
  pattern_title: "Electricity disconnection scare",
  pattern_title_hi: "बिजली कटने का डर",
  category: "electricity_disconnection",
  match_strength: "high",
  common_characteristics: [],
  common_characteristics_hi: [],
  matched_cues: ["disconnection threat"],
  guidance: "g",
  guidance_hi: "g",
};

function input(a: AssessmentResponse, over: Partial<Omit<UnifiedInput, "view">> = {}): UnifiedInput {
  return {
    view: buildAssessmentView(a, "en"),
    message: na<MessageChecks>(),
    anomaly: na(),
    impersonation: na(),
    intent: done(intent("consistent", "NONE")),
    ...over,
  };
}

describe("unified assessment view: precedence", () => {
  it("a deterministic strong warning always leads; other high findings are named in the summary", () => {
    const u = buildUnifiedView(input(strongOverpayment(), { intent: done(intent("mismatch")), anomaly: done(anomaly()) }));
    assert.equal(u.primary, "deterministic");
    assert.equal(u.tone, "critical");
    assert.deepEqual(u.alsoInSummary.map((f) => f.kind), ["direction_conflict", "unusual_amount"]);
    assert.equal(u.findings[0].kind, "direction_conflict");
  });

  it("a direction conflict leads over a generic 'could not compare' and is critical", () => {
    const u = buildUnifiedView(input(insufficient(), { intent: done(intent("mismatch")) }));
    assert.equal(u.primary, "direction_conflict");
    assert.equal(u.tone, "critical");
    assert.equal(u.lead?.kind, "direction_conflict");
    assert.deepEqual(u.alsoInSummary, []);
  });

  it("no detected mismatch with a high anomaly: advisory lead, no reassurance, Finish demoted", () => {
    const u = buildUnifiedView(input(assessment(), { anomaly: done(anomaly()) }));
    assert.equal(u.primary, "advisory");
    assert.equal(u.tone, "warning");
    assert.equal(u.suppressReassurance, true);
    assert.equal(u.demoteFinish, true);
  });

  it("no detected mismatch and nothing raised keeps the deterministic result and Finish", () => {
    const u = buildUnifiedView(input(assessment(), { anomaly: done(anomaly("NONE")), impersonation: done(lookalike("NONE")) }));
    assert.equal(u.primary, "deterministic");
    assert.equal(u.findings.length, 0);
    assert.equal(u.suppressReassurance, false);
    assert.equal(u.demoteFinish, false);
    assert.deepEqual(u.clear.sort(), ["anomaly", "impersonation", "intent"]);
  });

  it("a review-level message finding replaces reassurance but does not demote Finish or take the lead", () => {
    const medium: ScamAnalysis = { concern_level: "MEDIUM", signals: [{ kind: "manipulation", label: "URGENCY", strength: "low", matched_evidence: ["today"] }], recommended_action: null };
    const u = buildUnifiedView(input(assessment(), { message: done({ scam: medium, patterns: [] }) }));
    assert.equal(u.primary, "deterministic");
    assert.equal(u.findings[0].level, "review");
    assert.equal(u.suppressReassurance, true);
    assert.equal(u.demoteFinish, false);
  });

  it("orders high findings: direction, lookalike, unusual amount, message", () => {
    const u = buildUnifiedView(
      input(assessment(), {
        message: done({ scam: scamHigh, patterns: [pattern] }),
        anomaly: done(anomaly()),
        impersonation: done(lookalike()),
        intent: done(intent("mismatch")),
      }),
    );
    assert.deepEqual(u.findings.map((f) => f.kind), ["direction_conflict", "lookalike_recipient", "unusual_amount", "message_pressure"]);
    assert.equal(u.primary, "direction_conflict");
    assert.equal(u.alsoInSummary.length, 3);
  });
});

describe("unified assessment view: confirmation, checks and duplicates", () => {
  it("a required confirmation is never displaced and shows no findings yet", () => {
    const u = buildUnifiedView(input(confirmation(), { intent: done(intent("mismatch")), anomaly: done(anomaly()) }));
    assert.equal(u.primary, "deterministic");
    assert.deepEqual(u.findings, []);
    assert.deepEqual(u.alsoInSummary, []);
  });

  it("unavailable checks are reported as unavailable, never as clear, and raise no finding", () => {
    const u = buildUnifiedView(input(assessment(), { anomaly: unavailable(), impersonation: unavailable(), intent: unavailable() }));
    assert.deepEqual(u.unavailable, ["anomaly", "impersonation", "intent"]);
    assert.deepEqual(u.clear, []);
    assert.equal(u.findings.length, 0);
    assert.equal(u.primary, "deterministic");
  });

  it("pending and not-applicable checks are distinguished", () => {
    const u = buildUnifiedView(input(assessment(), { anomaly: { status: "pending", data: null } }));
    assert.deepEqual(u.pending, ["anomaly"]);
    assert.ok(!u.unavailable.includes("impersonation") && !u.clear.includes("impersonation"));
  });

  it("stale or partial data in a non-completed check is ignored", () => {
    const stale: CheckResult<PaymentAnomalyResponse> = { status: "unavailable", data: anomaly() };
    const u = buildUnifiedView(input(assessment(), { anomaly: stale }));
    assert.equal(u.findings.length, 0);
  });

  it("the classifier and the pattern library describing one concern give one finding", () => {
    const checks = { scam: scamHigh, patterns: [pattern] };
    const u = buildUnifiedView(input(assessment(), { message: done(checks) }));
    assert.equal(u.findings.filter((f) => f.kind === "message_pressure").length, 1);
    assert.deepEqual(duplicatePatternIds(checks), ["electricity_disconnection_scare"]);
    const f = u.findings[0];
    assert.ok(f.kind === "message_pressure" && f.pattern?.title === "Electricity disconnection scare");
    assert.ok(f.kind === "message_pressure" && f.techniques[0].label === "THREAT"); // strongest first
    // "disconnected" supports two signals but is listed once, under the strongest technique.
    const spans = f.kind === "message_pressure" ? f.techniques.flatMap((x) => x.evidence) : [];
    assert.equal(spans.length, new Set(spans).size);
  });
});

describe("unified assessment view: money is never recomputed", () => {
  it("passes amounts through as the exact strings from the responses", () => {
    const a = strongOverpayment();
    const u = buildUnifiedView(input(a, { anomaly: done(anomaly()), intent: done(intent("mismatch")) }));
    const unusual = u.findings.find((f) => f.kind === "unusual_amount");
    assert.ok(unusual && unusual.kind === "unusual_amount");
    assert.equal(unusual.proposed, "12000.00");
    assert.equal(unusual.median, "510.00");
    assert.equal(unusual.ratio, "23.53");
    const direction = u.findings.find((f) => f.kind === "direction_conflict");
    assert.ok(direction && direction.kind === "direction_conflict" && direction.amount === "2000.00");
    // The authoritative assessment is untouched.
    assert.equal(a.amounts.comparison?.difference, "4500.00");
    assert.equal(a.outcome, "strong_warning");
  });

  it("describes the amount comparison honestly", () => {
    assert.equal(buildUnifiedView(input(insufficient())).amountComparison, "not_compared");
    assert.equal(buildUnifiedView(input(assessment())).amountComparison, "match");
    assert.equal(buildUnifiedView(input(strongOverpayment())).amountComparison, "differ");
  });
});

describe("unified assessment view: refund direction context (6F.2)", () => {
  /** The real refund response: insufficient_information because the message does not ask for a payment. */
  const refundAssessment = () =>
    assessment({
      outcome: "insufficient_information",
      amounts: { expected: null, proposed: { amount: "2000.00", currency: "INR" }, comparison: null },
      recipient: { status: "not_comparable", reason: "expected_missing", expected: null, proposed: null },
      signals: [
        { code: "recipient_not_comparable", severity: "info", reason: "expected_missing", details: {} },
        { code: "insufficient_payment_context", severity: "info", reason: "no_payment_request", details: {} },
      ],
    });

  it("explains why amounts were not compared only when both responses support it", () => {
    const a = refundAssessment();
    const u = buildUnifiedView(input(a, { intent: done(intent("mismatch")) }));
    assert.equal(u.primary, "direction_conflict", "the direction conflict still leads");
    assert.equal(u.comparisonContext, "direction_not_comparable");
    assert.equal(a.outcome, "insufficient_information", "the backend outcome is unchanged");
  });

  it("no context for other reasons the backend could not compare", () => {
    const u = buildUnifiedView(input(insufficient(), { intent: done(intent("mismatch")) }));
    assert.equal(u.primary, "direction_conflict");
    assert.equal(u.comparisonContext, null, "no_requested_amount is a different reason: no invented explanation");
  });

  it("no context without a completed CREDIT→DEBIT intent mismatch", () => {
    assert.equal(buildUnifiedView(input(refundAssessment())).comparisonContext, null);
    assert.equal(buildUnifiedView(input(refundAssessment(), { intent: unavailable() })).comparisonContext, null);
    assert.equal(buildUnifiedView(input(refundAssessment(), { intent: done(intent("consistent", "NONE")) })).comparisonContext, null);
    const debitBoth = { ...intent("mismatch"), expected_direction: "DEBIT" } as IntentCheckResponse;
    assert.equal(buildUnifiedView(input(refundAssessment(), { intent: done(debitBoth) })).comparisonContext, null);
  });

  it("no context when a deterministic warning leads", () => {
    assert.equal(buildUnifiedView(input(strongOverpayment(), { intent: done(intent("mismatch")) })).comparisonContext, null);
  });
});
