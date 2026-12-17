import assert from "node:assert/strict";
import fs from "node:fs";
import { afterEach, beforeEach, describe, it } from "node:test";
import { COPY } from "./copy.ts";
import { INCIDENT_COPY } from "./incidentCopy.ts";
import type { IncidentResponse } from "./incidentTypes.ts";
import { draftIncident, patchIncident, type ApiResult } from "./kavach.ts";
import {
  aiDisclosure,
  capabilities,
  copyExactText,
  currentDraftReviewed,
  draftRequest,
  draftSource,
  EXTERNAL_CHANNELS,
  incidentStages,
  nextAction,
  planDraftError,
  planLifecycleError,
} from "./resolve.ts";

const API = new URL("../../../docs/examples/incidents/api/", import.meta.url);
const haveExamples = fs.existsSync(API);
interface Capture {
  request: { method: string; path: string; body: unknown };
  response: { status: number; location: string | null; body: unknown };
}
const capture = (name: string): Capture => JSON.parse(fs.readFileSync(new URL(`${name}.json`, API), "utf8"));
const incidentOf = (name: string): IncidentResponse => structuredClone(capture(name).response.body) as IncidentResponse;
type Failure = Extract<ApiResult<unknown>, { ok: false }>;
const fail = (kind: Failure["kind"], code: string, status = 409, extra: Partial<Failure> = {}): Failure => ({
  ok: false,
  status,
  kind,
  retryAfterSeconds: null,
  error: { code, message: "m", details: null, request_id: "r" },
  ...extra,
});

describe("draft request bodies", { skip: !haveExamples && "examples not present" }, () => {
  it("template: exactly mode and language, as in the committed capture", () => {
    assert.deepEqual(draftRequest("template", "en", false), capture("draft_template_english").request.body);
    assert.deepEqual(draftRequest("template", "hi", true), { mode: "template", language: "hi" });
  });
  it("AI without the customer's consent builds no request at all (never a silent template)", () => {
    assert.equal(draftRequest("ai", "en", false), null);
  });
  it("AI with consent sends consent_external_ai: true, exactly as the captures", () => {
    assert.deepEqual(draftRequest("ai", "en", true), capture("draft_ai_with_consent").request.body);
    assert.deepEqual(draftRequest("ai", "hi", true), capture("draft_ai_hindi_with_consent").request.body);
  });
});

describe("what the incident page may offer, from the server's record", { skip: !haveExamples && "examples not present" }, () => {
  it("a current template draft: review, copy and replacement (with confirmation) are offered", () => {
    const incident = incidentOf("draft_template_english");
    const can = capabilities(incident);
    assert.equal(can.hasCurrentDraft, true);
    assert.equal(can.canReview, true);
    assert.equal(can.canCopy, true);
    assert.equal(can.replacesCurrent, true);
    assert.equal(can.canAi, true);
    assert.equal(can.reviewed, false);
    assert.equal(nextAction(incident), "review");
    assert.equal(draftSource(incident.draft!), "template");
  });
  it("a stale draft has no text: it is never shown, copied or reviewed, and preparing again is the next step", () => {
    for (const name of ["get_incident_with_stale_draft", "patch_update_facts_makes_draft_stale"]) {
      const incident = incidentOf(name);
      const can = capabilities(incident);
      assert.equal(incident.draft_state, "stale", name);
      assert.equal(can.stale, true);
      assert.equal(can.hasCurrentDraft, false);
      assert.equal(can.canCopy, false);
      assert.equal(can.canReview, false);
      assert.equal(can.replacesCurrent, false);
      assert.equal(can.canDraft, true);
      assert.equal(nextAction(incident), "prepare_again");
      assert.ok(incident.stale_draft_notice, "the server's stale notice is shown");
    }
  });
  it("staleness is the server's: a facts update that keeps the draft current stays current", () => {
    const incident = incidentOf("draft_template_english");
    incident.timeline.push({ code: "facts_updated", at: "2026-12-15T10:02:00Z", actor: "customer", channel: null, mode: null });
    assert.equal(capabilities(incident).hasCurrentDraft, true, "a description-only edit does not make the draft stale");
  });
  it("reviewed: only the current draft's review counts; a newer draft needs a new review", () => {
    const incident = incidentOf("patch_mark_reviewed");
    assert.equal(incident.status, "customer_reviewed");
    assert.equal(currentDraftReviewed(incident), true);
    assert.equal(capabilities(incident).canReview, false);
    assert.equal(nextAction(incident), "use_draft");
    incident.timeline.push({ code: "draft_generated", at: "2026-12-15T11:00:00Z", actor: "system", channel: null, mode: "ai" });
    assert.equal(currentDraftReviewed(incident), false);
  });
  it("external submission: customer-reported, verified false, cannot be reported twice, drafting still open", () => {
    const incident = incidentOf("patch_report_external_submission");
    const can = capabilities(incident);
    assert.equal(incident.external_submission?.verified, false);
    assert.equal(incident.external_submission?.reported_by, "customer");
    assert.equal(can.reported, true);
    assert.equal(can.canReport, false);
    assert.equal(can.canDraft, true);
    assert.equal(nextAction(incident), "reported");
  });
  it("closed: read-only. No draft, AI, review, report or close; a current draft stays copyable", () => {
    const incident = incidentOf("patch_close");
    const can = capabilities(incident);
    assert.equal(can.closed, true);
    for (const key of ["canDraft", "canAi", "canReview", "canReport", "canClose", "replacesCurrent"] as const) assert.equal(can[key], false, key);
    assert.equal(can.canCopy, incident.draft_state === "current");
    assert.equal(nextAction(incident), "closed");
  });
  it("exhausted AI allowance: AI is not offered, the standard template still is", () => {
    const incident = incidentOf("draft_template_english");
    incident.ai_drafts = { used: 3, limit: 3, remaining: 0 };
    const can = capabilities(incident);
    assert.equal(can.aiExhausted, true);
    assert.equal(can.canAi, false);
    assert.equal(can.canDraft, true);
  });
  it("the allowance shown is the server's number, never a frontend count", () => {
    const incident = incidentOf("draft_ai_with_consent");
    const text = INCIDENT_COPY.en.resolve.ai.allowance(incident.ai_drafts.remaining, incident.ai_drafts.limit);
    assert.equal(text, `AI drafts left for this incident: ${incident.ai_drafts.remaining} of ${incident.ai_drafts.limit}.`);
  });
});

describe("how a draft was made is labelled from its metadata", { skip: !haveExamples && "examples not present" }, () => {
  it("template, mock and live are told apart by generation.execution", () => {
    const template = incidentOf("draft_template_english").draft!;
    const mock = incidentOf("draft_ai_with_consent").draft!;
    assert.equal(draftSource(template), "template");
    assert.equal(mock.generation.execution, "mock");
    assert.equal(draftSource(mock), "mock");
    const live = structuredClone(mock);
    live.generation = { ...live.generation, execution: "live", provider: "gemini", consent_external_ai: true };
    assert.equal(draftSource(live), "live");
    const labels = INCIDENT_COPY.en.resolve.preview.source;
    assert.notEqual(labels.mock, labels.live);
    assert.match(labels.mock, /simulated/);
    assert.doesNotMatch(labels.template, /AI/);
  });
  it("the AI disclosure follows readiness, and is conservative when the mode is unknown", () => {
    assert.equal(aiDisclosure("mock"), "mock");
    assert.equal(aiDisclosure("live"), "live");
    assert.equal(aiDisclosure(null), "unknown");
    assert.equal(aiDisclosure(undefined), "unknown");
    for (const lang of ["en", "hi"] as const) {
      const d = INCIDENT_COPY[lang].resolve.ai.disclosure;
      assert.notEqual(d.mock, d.live);
      assert.match(d.live, /Gemini/);
      assert.match(d.unknown, /Gemini/);
    }
    assert.match(INCIDENT_COPY.en.resolve.ai.disclosure.live, /amounts, dates, names and description are not sent/);
    assert.match(INCIDENT_COPY.en.resolve.ai.disclosure.mock, /nothing is sent to an external AI service/);
  });
});

describe("progress stages", { skip: !haveExamples && "examples not present" }, () => {
  it("uses only server timestamps; pending stages and guidance have no time", () => {
    const incident = incidentOf("patch_report_external_submission");
    const stages = Object.fromEntries(incidentStages(incident).map((stage) => [stage.key, stage]));
    assert.equal(stages.guidance.at, null);
    assert.equal(stages.external.state, "done");
    assert.equal(stages.external.at, incident.external_submission?.reported_at);
    assert.equal(stages.closed.state, "pending");
    assert.equal(stages.closed.at, null);
    const timestamps = new Set(incident.timeline.map((event) => event.at).concat(incident.created_at, incident.draft?.generated_at ?? []));
    if (incident.external_submission) timestamps.add(incident.external_submission.reported_at);
    for (const stage of Object.values(stages)) if (stage.at) assert.ok(timestamps.has(stage.at), stage.key);
  });
  it("a stale draft needs attention; a submission is never inferred from a review", () => {
    const stale = Object.fromEntries(incidentStages(incidentOf("get_incident_with_stale_draft")).map((stage) => [stage.key, stage]));
    assert.equal(stale.draft.state, "attention");
    const reviewed = Object.fromEntries(incidentStages(incidentOf("patch_mark_reviewed")).map((stage) => [stage.key, stage]));
    assert.equal(reviewed.reviewed.state, "done");
    assert.equal(reviewed.external.state, "pending");
  });
});

describe("draft failures: honest messages, no automatic fallback or retry", () => {
  it("allowance used up: say so, offer the template as a choice, re-read", () => {
    const plan = planDraftError(fail("conflict", "draft_limit_reached"), "ai");
    assert.equal(plan.message, "draftLimit");
    assert.equal(plan.offerTemplate, true);
    assert.equal(plan.effect, "reload");
  });
  for (const [code, status, message] of [
    ["ai_provider_unavailable", 503, "aiUnavailable"],
    ["ai_provider_error", 502, "aiUnavailable"],
    ["ai_output_invalid", 502, "aiInvalid"],
    ["ai_timeout", 504, "aiTimeout"],
  ] as const) {
    it(`${code}: no draft is invented, the template is offered, the allowance is re-read`, () => {
      const plan = planDraftError(fail(status === 503 ? "unavailable" : "provider", code, status), "ai");
      assert.equal(plan.message, message);
      assert.equal(plan.offerTemplate, true);
      assert.equal(plan.allowanceMayHaveChanged, true);
      assert.equal(plan.effect, "reload");
    });
  }
  it("the browser stopping after 75 s is an unknown outcome: read back, never resend", () => {
    const plan = planDraftError(fail("timeout", "timeout", 0), "ai");
    assert.equal(plan.message, "draftOutcomeUnknown");
    assert.equal(plan.outcomeUnknown, true);
    assert.equal(plan.effect, "reload");
    assert.equal(plan.offerTemplate, false);
  });
  it("rate limit honours Retry-After", () => {
    const plan = planDraftError(fail("rate_limited", "ai_rate_limited", 429, { retryAfterSeconds: 7 }), "ai");
    assert.equal(plan.message, "aiRateLimited");
    assert.equal(plan.waitSeconds, 7);
  });
  it("missing consent (422) asks again and sends nothing by itself", () => {
    const plan = planDraftError(fail("validation", "validation_error", 422), "ai");
    assert.equal(plan.message, "consentMissing");
    assert.equal(plan.effect, "stay");
  });
  it("facts changed during generation, closed, gone and cancelled", () => {
    const changed = fail("conflict", "invalid_transition");
    changed.error.details = { reason: "facts_changed_during_generation" };
    assert.equal(planDraftError(changed, "ai").message, "factsChanged");
    assert.equal(planDraftError(fail("conflict", "incident_closed"), "template").message, "closed");
    assert.equal(planDraftError(fail("not_found", "incident_not_found", 404), "template").effect, "incident_gone");
    assert.equal(planDraftError(fail("aborted", "aborted", 0), "ai").effect, "none");
  });
  it("lifecycle changes: closed and invalid transitions re-read; an unknown outcome is checked, not repeated", () => {
    assert.equal(planLifecycleError(fail("conflict", "incident_closed")).message, "closed");
    assert.equal(planLifecycleError(fail("conflict", "invalid_transition")).effect, "reload");
    const unknown = planLifecycleError(fail("timeout", "timeout", 0));
    assert.equal(unknown.message, "updateOutcomeUnknown");
    assert.equal(unknown.outcomeUnknown, true);
    assert.equal(unknown.effect, "reload");
  });
});

describe("draft and lifecycle requests through the client: one request each, exact bodies", { skip: !haveExamples && "examples not present" }, () => {
  const realFetch = globalThis.fetch;
  let calls: Array<{ url: string; init: RequestInit }> = [];
  const SESSION = "11111111-1111-4111-8111-111111111111";
  beforeEach(() => {
    (globalThis as unknown as { window: unknown }).window = {
      sessionStorage: { getItem: () => SESSION, setItem: () => undefined },
      crypto: { randomUUID: () => SESSION },
    };
  });
  afterEach(() => {
    globalThis.fetch = realFetch;
    delete (globalThis as unknown as { window?: unknown }).window;
  });
  const replay = (status: number, body: unknown) => {
    calls = [];
    globalThis.fetch = (async (url: string, init: RequestInit) => {
      calls.push({ url: String(url), init });
      return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    }) as typeof fetch;
  };
  it("a failed AI draft is sent once and not turned into a template", async () => {
    replay(503, { error: { code: "ai_provider_unavailable", message: "m", details: null, request_id: "r" } });
    const result = await draftIncident("00000000-0000-4000-8000-000000000001", draftRequest("ai", "en", true)!);
    assert.equal(result.ok, false);
    assert.equal(calls.length, 1);
    assert.deepEqual(JSON.parse(String(calls[0].init.body)), { mode: "ai", language: "en", consent_external_ai: true });
  });
  for (const [name, body] of [
    ["patch_mark_reviewed", { action: "mark_reviewed" }],
    ["patch_report_external_submission", { action: "report_external_submission", channel: "bank" }],
    ["patch_close", { action: "close" }],
  ] as const) {
    it(`${body.action}: the exact documented body, once`, async () => {
      const c = capture(name);
      assert.deepEqual(c.request.body, body);
      replay(c.response.status, c.response.body);
      const result = await patchIncident("00000000-0000-4000-8000-000000000001", body);
      assert.equal(result.ok, true);
      assert.equal(calls.length, 1);
      assert.deepEqual(JSON.parse(String(calls[0].init.body)), body);
    });
  }
  it("every external channel the API accepts has a label, and nothing else is asked", () => {
    assert.deepEqual([...EXTERNAL_CHANNELS].sort(), ["bank", "cybercrime_portal", "other", "payment_app", "police", "rbi_complaint_portal"]);
    for (const lang of ["en", "hi"] as const) for (const channel of EXTERNAL_CHANNELS) assert.ok(INCIDENT_COPY[lang].resolve.external.channels[channel]);
  });
});

describe("copying the complaint", () => {
  it("writes exactly copy_text, with Hindi and line breaks intact", async () => {
    const text = "विषय: भुगतान\nपंक्ति दो\n- ₹4,999";
    let written: string | null = null;
    assert.equal(await copyExactText(text, { writeText: async (value) => void (written = value) }), "copied");
    assert.equal(written, text);
  });
  it("a refused permission or a missing clipboard is a failure (manual copy is offered)", async () => {
    assert.equal(await copyExactText("x", { writeText: async () => Promise.reject(new DOMException("denied", "NotAllowedError")) }), "failed");
    assert.equal(await copyExactText("x", null), "failed");
    assert.equal(await copyExactText("x", undefined), "failed");
  });
});

describe("RESOLVE and session wording", () => {
  it("never claims submission, verification, refunds or resolution", () => {
    const flatten = (value: unknown): string[] =>
      typeof value === "string"
        ? [value]
        : typeof value === "function"
          ? [String((value as (...a: unknown[]) => unknown)("X", "Y"))]
          : value && typeof value === "object"
            ? Object.values(value).flatMap(flatten)
            : [];
    const sentences = flatten(INCIDENT_COPY.en.resolve).flatMap((text) => text.split(/(?<=[.:])\s+/));
    for (const sentence of sentences) {
      if (/\b(not|no|never|cannot|does not|nothing)\b/i.test(sentence)) continue;
      assert.doesNotMatch(sentence, /\b(submitted to|verified|guaranteed|refund(ed)?|resolved|acknowledged|complaint number|money back)\b/i, sentence);
    }
    assert.doesNotMatch(COPY.en.home.resolve.body, /submit complaints automatically|get your money back|guaranteed resolution|bank-verified/i);
  });
  it("redaction and retention wording does not promise more than the backend does", () => {
    assert.doesNotMatch(INCIDENT_COPY.en.details.descriptionHint, /removes anything/);
    assert.match(INCIDENT_COPY.en.details.descriptionHint, /cannot catch everything/);
    for (const line of INCIDENT_COPY.en.review.explain) assert.doesNotMatch(line, /then removed|deleted/);
    assert.doesNotMatch(COPY.en.analysis.transparency.retention(24), /removed/);
  });
  it("new session wording: keeps the current session by default and never implies deletion or closure", () => {
    for (const lang of ["en", "hi"] as const) {
      const reset = COPY[lang].reset;
      assert.ok(reset.cancel && reset.confirm && reset.incident("KVC-DEMO-ABCDEFGH").includes("KVC-DEMO-ABCDEFGH"));
    }
    assert.equal(COPY.en.reset.cancel, "Keep current session");
    assert.equal(COPY.en.reset.confirm, "Start new session");
    assert.match(COPY.en.reset.incident("R"), /does not delete records already saved on the server/);
    assert.match(COPY.en.reset.noServerChange, /Nothing is deleted or closed/);
  });
});

describe("incident page sections", () => {
  it("arrow keys wrap, Home and End jump, other keys do nothing", async () => {
    const { tabAfterKey } = await import("./resolve.ts");
    assert.equal(tabAfterKey("overview", "ArrowRight"), "protection");
    assert.equal(tabAfterKey("complaint", "ArrowRight"), "overview");
    assert.equal(tabAfterKey("overview", "ArrowLeft"), "complaint");
    assert.equal(tabAfterKey("protection", "Home"), "overview");
    assert.equal(tabAfterKey("protection", "End"), "complaint");
    assert.equal(tabAfterKey("protection", "Enter"), null);
  });
  it("every section has a label in both languages", async () => {
    const { INCIDENT_TABS } = await import("./resolve.ts");
    for (const lang of ["en", "hi"] as const) for (const tab of INCIDENT_TABS) assert.ok(INCIDENT_COPY[lang].overview.tabs[tab]);
  });
});
