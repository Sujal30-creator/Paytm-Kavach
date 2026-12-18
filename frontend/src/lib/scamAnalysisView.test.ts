import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, it } from "node:test";
import { buildAnalysisView } from "./analysisView.ts";
import { matchSemanticPatterns } from "./kavach.ts";
import { SCAM_COPY } from "./scamCopy.ts";
import type { AnalysisResponse } from "./types.ts";

describe("scam analysis copy & safety wording", () => {
  it("defines matching English and Hindi keys for all techniques, categories, concern levels, and strengths", () => {
    assert.deepEqual(Object.keys(SCAM_COPY.en).sort(), Object.keys(SCAM_COPY.hi).sort());
    assert.deepEqual(Object.keys(SCAM_COPY.en.techniques).sort(), Object.keys(SCAM_COPY.hi.techniques).sort());
    assert.deepEqual(Object.keys(SCAM_COPY.en.categories).sort(), Object.keys(SCAM_COPY.hi.categories).sort());
    assert.deepEqual(
      Object.keys(SCAM_COPY.en.concernBadge).sort(),
      Object.keys(SCAM_COPY.hi.concernBadge).sort(),
    );
    assert.deepEqual(
      Object.keys(SCAM_COPY.en.strengthLabel).sort(),
      Object.keys(SCAM_COPY.hi.strengthLabel).sort(),
    );
    assert.equal(Object.keys(SCAM_COPY.en.techniques).length, 8);
    assert.equal(Object.keys(SCAM_COPY.en.categories).length, 10);
    assert.deepEqual(
      Object.keys(SCAM_COPY.en.semanticMatchLabel).sort(),
      Object.keys(SCAM_COPY.hi.semanticMatchLabel).sort(),
    );

    const serialized = JSON.stringify(SCAM_COPY);
    for (const forbidden of ["verified", "guaranteed", "genuine", "safe"]) {
      assert.equal(new RegExp(`\\b${forbidden}\\b`, "i").test(serialized), false, forbidden);
    }
  });
});

describe("buildAnalysisView scam_analysis propagation", () => {
  it("preserves scam_analysis from the backend response and defaults to null when absent", () => {
    const base: AnalysisResponse = {
      analysis_id: "00000000-0000-4000-8000-000000000001",
      input_type: "text",
      status: "completed",
      created_at: "2026-12-15T10:00:00Z",
      expires_at: "2026-12-16T10:00:00Z",
      result: {
        detected_language: "en",
        financial_intent: "payment_request",
        message_category: "utility_bill",
        claimed_organisation: null,
        claimed_recipient: null,
        payment_purpose: "Electricity bill",
        requested_amount: { amount: "499.00", currency: "INR" },
        requested_amount_grounding: "grounded",
        amount_ambiguity: false,
        amounts: [],
        deadlines: [],
        urgency_indicators: [],
        evidence: [],
        observed_facts: [],
        inferred_concerns: [],
        missing_information: [],
        ambiguity_indicators: [],
        explanation: "Example.",
        suggested_next_steps: [],
      },
      meta: {
        provider: "mock",
        execution_mode: "mock",
        model: null,
        prompt_version: "v1",
        schema_version: "1",
        external_ai_processing: false,
        persistence: "ephemeral",
        verification_performed: false,
        request_id: "req-1",
      },
    };

    assert.equal(buildAnalysisView(base).scamAnalysis, null);

    const withScam: AnalysisResponse = {
      ...base,
      result: {
        ...base.result,
        scam_analysis: {
          concern_level: "HIGH",
          signals: [
            {
              kind: "manipulation",
              label: "URGENCY",
              strength: "high",
              matched_evidence: ["urgent", "today"],
            },
          ],
          recommended_action: "Take a moment to verify the request through official channels before paying.",
        },
      },
    };
    const view = buildAnalysisView(withScam);
    assert.equal(view.scamAnalysis?.concern_level, "HIGH");
    assert.equal(view.scamAnalysis?.signals[0]?.label, "URGENCY");
  });

  it("reads scam_analysis from the committed urgent_electricity_bill_499 fixture when present", () => {
    const fixtureUrl = new URL("../../../docs/examples/analysis/urgent_electricity_bill_499.json", import.meta.url);
    if (!fs.existsSync(fixtureUrl)) return;
    const raw = JSON.parse(fs.readFileSync(fixtureUrl, "utf8")) as AnalysisResponse;
    const view = buildAnalysisView(raw);
    assert.ok(view.scamAnalysis);
    assert.equal(view.scamAnalysis.concern_level, "HIGH");
    assert.ok(view.semanticPatterns.length >= 1);
  });

  it("matchSemanticPatterns posts to /api/v1/analysis/semantic-match", async () => {
    const calls: { url: string; init: RequestInit }[] = [];
    const originalFetch = globalThis.fetch;
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), init: init ?? {} });
      return new Response(
        JSON.stringify({
          scam_analysis: null,
          semantic_patterns: [
            {
              pattern_id: "fake_kyc_verification",
              pattern_title: "Fake KYC verification",
              pattern_title_hi: "नकली KYC सत्यापन",
              category: "fake_kyc_update",
              match_strength: "high",
              common_characteristics: ["Threat of account suspension."],
              common_characteristics_hi: ["खाता बंद होने की धमकी।"],
              matched_cues: ["KYC / account verification"],
              guidance: "Verify the request independently through your bank's official channels.",
              guidance_hi: "आधिकारिक चैनलों से जाँच करें।",
            },
          ],
          meta: { ai_used: false, verification_performed: false, request_id: "req-1" },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    }) as typeof fetch;

    try {
      const res = await matchSemanticPatterns("Aapka account suspend hone wala hai.");
      assert.equal(res.ok, true);
      if (res.ok) {
        assert.equal(res.data.semantic_patterns[0]?.pattern_id, "fake_kyc_verification");
      }
      assert.ok(calls[0].url.endsWith("/api/v1/analysis/semantic-match"));
      assert.equal(calls[0].init.method, "POST");
    } finally {
      globalThis.fetch = originalFetch;
    }
  });
});
