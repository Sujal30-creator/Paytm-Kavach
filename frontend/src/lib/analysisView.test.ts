import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, it } from "node:test";
import { buildAnalysisView, KNOWN_ROLES, moneyText, retentionHours } from "./analysisView.ts";
import { COPY } from "./copy.ts";
import { createRunTracker } from "./requestRun.ts";
import type { AnalysisResponse, AnalysisResult, ExtractedAmount } from "./types";
function result(overrides: Partial<AnalysisResult> = {}): AnalysisResult {
  return {
    detected_language: "en",
    financial_intent: "payment_request",
    message_category: "utility_bill",
    claimed_organisation: null,
    claimed_recipient: null,
    payment_purpose: null,
    requested_amount: null,
    requested_amount_grounding: null,
    amount_ambiguity: false,
    amounts: [],
    deadlines: [],
    urgency_indicators: [],
    evidence: [],
    observed_facts: [],
    inferred_concerns: [],
    missing_information: [],
    ambiguity_indicators: [],
    explanation: "Explanation.",
    suggested_next_steps: [],
    ...overrides,
  };
}
function response(
  overrides: Partial<AnalysisResult> = {},
  top: Partial<AnalysisResponse> = {},
): AnalysisResponse {
  return {
    analysis_id: "00000000-0000-4000-8000-000000000000",
    input_type: "text",
    status: "completed",
    created_at: "2025-01-01T10:00:00Z",
    expires_at: "2025-01-02T10:00:00Z",
    result: result(overrides),
    meta: {
      provider: "mock",
      execution_mode: "mock",
      model: null,
      prompt_version: "v1",
      schema_version: "1",
      external_ai_processing: false,
      persistence: "ephemeral",
      verification_performed: false,
      request_id: "r1",
    },
    ...top,
  };
}
function amount(value: string, role: string, grounding: ExtractedAmount["grounding"] = "grounded", evidence?: string): ExtractedAmount {
  return { amount: value, currency: "INR", role, grounding, evidence_text: evidence ?? null };
}
describe("requested amount and grounding", () => {
  it("grounded text amount: shown, no confirmation needed, may continue with emphasis", () => {
    const view = buildAnalysisView(
      response({
        requested_amount: { amount: "499.00", currency: "INR" },
        requested_amount_grounding: "grounded",
        amounts: [amount("499.00", "requested")],
      }),
    );
    assert.equal(view.kind, "payment_request");
    assert.equal(view.amountSituation, "grounded");
    assert.deepEqual(view.requestedAmount, { amount: "499.00", currency: "INR", currencyUnclear: false });
    assert.equal(view.needsConfirmation, false);
    assert.equal(view.continueEmphasis, "primary");
    assert.equal(view.showBreakdown, false, "a single listed amount that repeats the requested amount is not a breakdown");
  });
  it("screenshot amount needs confirmation and is never presented as grounded", () => {
    const view = buildAnalysisView(
      response(
        { requested_amount: { amount: "1200.00", currency: "INR" }, requested_amount_grounding: "not_checkable", amounts: [amount("1200.00", "requested", "not_checkable")] },
        { input_type: "image" },
      ),
    );
    assert.equal(view.amountSituation, "image_unconfirmed");
    assert.equal(view.needsConfirmation, true);
  });
  it("amount written only in words (text input, not checkable) is kept apart from a screenshot amount", () => {
    const view = buildAnalysisView(
      response({ requested_amount: { amount: "500.00", currency: "INR" }, requested_amount_grounding: "not_checkable" }),
    );
    assert.equal(view.amountSituation, "words_only");
    assert.equal(view.needsConfirmation, true);
  });
  it("an amount the backend could not ground needs confirmation too", () => {
    const view = buildAnalysisView(
      response({ requested_amount: { amount: "10.00", currency: "INR" }, requested_amount_grounding: "not_grounded" }),
    );
    assert.equal(view.amountSituation, "not_grounded");
    assert.equal(view.needsConfirmation, true);
  });
  it("competing amounts: no requested amount is chosen, the candidates are labelled possible", () => {
    const view = buildAnalysisView(
      response({
        amount_ambiguity: true,
        amounts: [amount("500.00", "requested"), amount("1000.00", "requested")],
        ambiguity_indicators: ["amount_ambiguous"],
      }),
    );
    assert.equal(view.amountSituation, "ambiguous");
    assert.equal(view.requestedAmount, null, "the first, last or largest amount is never used as a fallback");
    assert.equal(view.needsConfirmation, true);
    assert.deepEqual(
      view.breakdown.map((row) => [row.amount, row.possibleOnly]),
      [
        ["500.00", true],
        ["1000.00", true],
      ],
    );
    assert.equal(view.showBreakdown, false, "the possible amounts are listed once, in the amount summary");
  });
  it("ambiguity wins even if a requested amount field is present", () => {
    const view = buildAnalysisView(
      response({ amount_ambiguity: true, requested_amount: { amount: "500.00", currency: "INR" }, requested_amount_grounding: "grounded" }),
    );
    assert.equal(view.requestedAmount, null);
  });
  it("no requested amount: none is invented from the listed amounts", () => {
    const view = buildAnalysisView(response({ amounts: [amount("2000.00", "other")] }));
    assert.equal(view.amountSituation, "none");
    assert.equal(view.requestedAmount, null);
  });
});
describe("amount breakdown (roles come from the backend, nothing is calculated)", () => {
  const unambiguous = response({
    requested_amount: { amount: "500.00", currency: "INR" },
    requested_amount_grounding: "grounded",
    amounts: [amount("1500.00", "total_due"), amount("1000.00", "already_paid"), amount("500.00", "requested")],
  });
  it("lists every amount with its backend role, in the backend order", () => {
    const view = buildAnalysisView(unambiguous);
    assert.equal(view.showBreakdown, true);
    assert.deepEqual(
      view.breakdown.map((row) => [row.role, row.amount]),
      [
        ["total_due", "1500.00"],
        ["already_paid", "1000.00"],
        ["requested", "500.00"],
      ],
    );
    assert.equal(view.requestedAmount?.amount, "500.00");
  });
  it("never produces an amount that the response does not contain (no sums, differences or balances)", () => {
    const view = buildAnalysisView(unambiguous);
    const present = new Set(unambiguous.result.amounts.map((a) => a.amount));
    const shown = [view.requestedAmount?.amount, ...view.breakdown.map((row) => row.amount)];
    for (const value of shown) assert.ok(value && present.has(value), `unexpected amount ${value}`);
  });
  it("keeps repeated amounts as separate obligations", () => {
    const view = buildAnalysisView(
      response({ amounts: [amount("500.00", "requested"), amount("500.00", "late_fee"), amount("500.00", "requested")] }),
    );
    assert.equal(view.breakdown.length, 3);
    assert.deepEqual(view.breakdown.map((row) => row.role), ["requested", "late_fee", "requested"]);
  });
  it("an unknown role is shown as 'other' instead of leaking the raw value", () => {
    const view = buildAnalysisView(response({ amounts: [amount("5.00", "cashback_new_kind")] }));
    assert.equal(view.breakdown[0].role, "other");
  });
  it("supports every documented role", () => {
    const roles = ["requested", "total_due", "already_paid", "minimum_due", "late_fee", "discount", "reference", "other", "unclear"];
    const view = buildAnalysisView(response({ amounts: roles.map((role) => amount("1.00", role)) }));
    assert.deepEqual(view.breakdown.map((row) => row.role), roles);
    assert.deepEqual([...KNOWN_ROLES].sort(), [...roles].sort());
  });
  it("a currency that is not INR is not relabelled as rupees", () => {
    const view = buildAnalysisView(response({ amounts: [{ amount: "20.00", currency: "other", role: "other", grounding: "grounded" }] }));
    assert.equal(view.breakdown[0].currencyUnclear, true);
    assert.equal(moneyText("20.00", "other"), "20");
    assert.equal(moneyText("1500.00", "INR"), "₹1,500");
    assert.equal(moneyText("100000.00", null), "₹1,00,000");
  });
});
describe("kinds of result", () => {
  it("receipt: already-paid amount, no requested amount, nothing new is requested", () => {
    const view = buildAnalysisView(
      response({ financial_intent: "informational", amounts: [amount("1250.00", "already_paid")] }),
    );
    assert.equal(view.kind, "completed_payment");
    assert.equal(view.requestedAmount, null);
    assert.equal(view.continueEmphasis, "secondary");
    assert.equal(view.canContinue, true, "the existing review of a completed-payment message stays reachable");
  });
  it("insufficient input: no continue action, nothing invented", () => {
    const view = buildAnalysisView(response({ financial_intent: "cannot_determine" }, { status: "insufficient_input" }));
    assert.equal(view.kind, "insufficient");
    assert.equal(view.canContinue, false);
    assert.equal(view.requestedAmount, null);
  });
  it("unrelated message", () => {
    assert.equal(buildAnalysisView(response({ financial_intent: "not_financial" })).kind, "not_payment");
    assert.equal(buildAnalysisView(response({ financial_intent: "informational" })).kind, "not_payment");
  });
  it("sensitive requests (OTP, verification, reward) are flagged as kinds, not as fraud", () => {
    for (const intent of ["credential_or_otp_request", "account_verification_request", "refund_or_reward_offer"]) {
      assert.equal(buildAnalysisView(response({ financial_intent: intent as AnalysisResult["financial_intent"] })).kind, "sensitive_request");
    }
  });
  it("cannot determine on a completed analysis is 'no clear request'", () => {
    assert.equal(buildAnalysisView(response({ financial_intent: "cannot_determine" })).kind, "no_clear_request");
  });
  it("missing organisation and recipient stay null (nothing guessed)", () => {
    const view = buildAnalysisView(response({ claimed_recipient: { name: null, handle: null } }));
    assert.equal(view.claimedRecipient, null);
    assert.equal(view.claimedOrganisation, null);
    assert.equal(view.purpose, null);
  });
  it("a claimed recipient is carried as a claim", () => {
    const view = buildAnalysisView(response({ claimed_recipient: { name: "Sunrise Power", handle: "sunrise.power@kavachdemo" } }));
    assert.deepEqual(view.claimedRecipient, { name: "Sunrise Power", handle: "sunrise.power@kavachdemo" });
  });
});
describe("evidence", () => {
  it("states 'found' only when the backend says found_in_input is true", () => {
    const view = buildAnalysisView(
      response({
        evidence: [
          { text: "a", found_in_input: true },
          { text: "b", found_in_input: false },
          { text: "c", found_in_input: null },
        ],
      }),
    );
    assert.deepEqual(view.evidence.map((row) => row.state), ["found", "not_found", "unchecked"]);
  });
  it("keeps markup as plain text in the data (React escapes it when rendered)", () => {
    const view = buildAnalysisView(response({ evidence: [{ text: "<img src=x onerror=alert(1)>", found_in_input: true }] }));
    assert.equal(view.evidence[0].text, "<img src=x onerror=alert(1)>");
  });
});
describe("transparency metadata", () => {
  it("mock mode is a demonstration with no external processing", () => {
    const view = buildAnalysisView(response());
    assert.equal(view.transparency.demonstration, true);
    assert.equal(view.transparency.externalProcessing, false);
    assert.equal(view.transparency.retentionHours, 24);
  });
  it("live mode reports external processing and durable storage from the metadata", () => {
    const base = response();
    const live = buildAnalysisView({
      ...base,
      meta: { ...base.meta, provider: "gemini", execution_mode: "live", external_ai_processing: true, persistence: "durable" },
    });
    assert.equal(live.transparency.demonstration, false);
    assert.equal(live.transparency.externalProcessing, true);
    assert.equal(live.transparency.durable, true);
  });
  it("retention hours come from the two server timestamps and tolerate bad input", () => {
    assert.equal(retentionHours("2025-01-01T00:00:00Z", "2025-01-02T00:00:00Z"), 24);
    assert.equal(retentionHours("2025-01-01T00:00:00Z", "2025-01-01T00:00:00Z"), null);
    assert.equal(retentionHours("nonsense", "2025-01-02T00:00:00Z"), null);
  });
});
describe("English and Hindi labels", () => {
  const DEVANAGARI = /[\u0900-\u097F]/;
  const sections = ["roles", "grounding"] as const;
  it("every amount role and grounding value has a label in both languages", () => {
    for (const language of ["en", "hi"] as const) {
      for (const role of KNOWN_ROLES) assert.ok(COPY[language].analysis.breakdown.roles[role], `${language} role ${role}`);
      for (const key of ["grounded", "not_checkable", "not_grounded", "unknown"] as const) {
        assert.ok(COPY[language].analysis.breakdown.grounding[key], `${language} grounding ${key}`);
      }
    }
    assert.ok(sections.length);
  });
  it("both languages define exactly the same keys for every analysis label group", () => {
    for (const group of ["intents", "categories", "languages", "indicators", "amount", "kind", "evidence", "facts", "next", "transparency"] as const) {
      assert.deepEqual(
        Object.keys(COPY.hi.analysis[group]).sort(),
        Object.keys(COPY.en.analysis[group]).sort(),
        group,
      );
    }
  });
  it("Hindi labels are written in Devanagari, English ones are not", () => {
    for (const source of Object.values(COPY.hi.analysis.amount.source)) assert.match(source, DEVANAGARI);
    for (const role of KNOWN_ROLES) {
      assert.match(COPY.hi.analysis.breakdown.roles[role], DEVANAGARI);
      assert.doesNotMatch(COPY.en.analysis.breakdown.roles[role], DEVANAGARI);
    }
    assert.match(COPY.hi.analysis.heading, DEVANAGARI);
  });
  it("no sentence claims 'verified', 'safe', 'genuine' or 'guaranteed' (denials such as 'not verified' are allowed)", () => {
    const sentences = JSON.stringify(COPY.en.analysis)
      .split(/[.:"]/)
      .filter((sentence) => !/\b(not|cannot|no|n't|without)\b|whether/i.test(sentence));
    for (const sentence of sentences) {
      assert.doesNotMatch(sentence, /\b(verified|safe|genuine|authentic|guarantee[ds]?)\b/i, sentence);
    }
  });
  it("the amount source labels never call an amount verified", () => {
    for (const language of ["en", "hi"] as const) {
      for (const label of Object.values(COPY[language].analysis.amount.source)) assert.doesNotMatch(label, /verified|सत्यापित/i);
    }
  });
});
describe("late and cancelled responses", () => {
  it("a result is current only for the latest run", () => {
    const runs = createRunTracker();
    const first = runs.begin();
    assert.equal(runs.isCurrent(first.id), true);
    const second = runs.begin();
    assert.equal(first.signal.aborted, true, "starting a new run aborts the old one");
    assert.equal(runs.isCurrent(first.id), false);
    assert.equal(runs.isCurrent(second.id), true);
  });
  it("cancelling makes the pending result obsolete and aborts the request", () => {
    const runs = createRunTracker();
    const run = runs.begin();
    runs.cancel();
    assert.equal(run.signal.aborted, true);
    assert.equal(runs.isCurrent(run.id), false);
  });
  it("a new run after a cancel works normally", () => {
    const runs = createRunTracker();
    const cancelled = runs.begin();
    runs.cancel();
    const next = runs.begin();
    assert.equal(runs.isCurrent(cancelled.id), false);
    assert.equal(runs.isCurrent(next.id), true);
  });
});
describe("backend fixtures in docs/examples/analysis (skipped when the docs are absent)", () => {
  const dir = new URL("../../../docs/examples/analysis/", import.meta.url);
  it("every example builds a view without inventing an amount", (t) => {
    if (!fs.existsSync(dir)) return t.skip("examples not present in this copy");
    for (const name of fs.readdirSync(dir)) {
      if (!name.endsWith(".json") || name === "request.json") continue;
      const raw = JSON.parse(fs.readFileSync(new URL(name, dir), "utf8"));
      const analysis = (raw.response ?? raw) as AnalysisResponse;
      if (!analysis.result) continue;
      const view = buildAnalysisView(analysis);
      const present = new Set(analysis.result.amounts.map((a) => a.amount));
      if (analysis.result.requested_amount) present.add(analysis.result.requested_amount.amount);
      for (const row of view.breakdown) assert.ok(present.has(row.amount), `${name}: ${row.amount}`);
      if (view.requestedAmount) assert.ok(present.has(view.requestedAmount.amount), name);
      if (analysis.result.amount_ambiguity) assert.equal(view.requestedAmount, null, name);
      assert.ok(["payment_request", "completed_payment", "not_payment", "sensitive_request", "no_clear_request", "insufficient"].includes(view.kind), name);
    }
  });
});
