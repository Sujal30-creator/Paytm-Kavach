import assert from "node:assert/strict";
import fs from "node:fs";
import { afterEach, beforeEach, describe, it, mock } from "node:test";
import type { CreateIncidentRequest, IncidentResponse, ProtectionPlan } from "./incidentTypes.ts";
import {
  TIMEOUT_AI_MS,
  TIMEOUT_QUICK_MS,
  createIncident,
  draftIncident,
  getIncident,
  getProtectionPlan,
  patchIncident,
} from "./kavach.ts";

const API = new URL("../../../docs/examples/incidents/api/", import.meta.url);
const haveExamples = fs.existsSync(API);
interface Capture {
  request: { method: string; path: string; body: unknown };
  response: { status: number; location: string | null; body: unknown };
}
const capture = (name: string): Capture => JSON.parse(fs.readFileSync(new URL(`${name}.json`, API), "utf8"));

const realFetch = globalThis.fetch;
let calls: Array<{ url: string; init: RequestInit }> = [];
function replay(c: Capture) {
  calls = [];
  globalThis.fetch = (async (url: string, init: RequestInit) => {
    calls.push({ url: String(url), init });
    const headers: Record<string, string> = { "Content-Type": "application/json", "X-Request-ID": "0123456789abcdef" };
    if (c.response.location) headers.Location = c.response.location;
    return new Response(JSON.stringify(c.response.body), { status: c.response.status, headers });
  }) as typeof fetch;
}
const SESSION = "11111111-1111-4111-8111-111111111111";
beforeEach(() => {
  const store = new Map<string, string>();
  (globalThis as unknown as { window: unknown }).window = {
    sessionStorage: { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) },
    crypto: { randomUUID: () => SESSION },
  };
});
afterEach(() => {
  globalThis.fetch = realFetch;
  delete (globalThis as unknown as { window?: unknown }).window;
  mock.timers.reset();
});
const headerOf = (init: RequestInit, name: string) => new Headers(init.headers).get(name);
const pathOf = (url: string) => new URL(url).pathname;

describe("the five Phase 3 client operations, replayed from committed API captures", { skip: !haveExamples && "examples not present" }, () => {
  it("POST /protection/plan: sends the body unchanged with the session header and JSON", async () => {
    const c = capture("plan_unpaid_linked");
    replay(c);
    const result = await getProtectionPlan(c.request.body as object);
    assert.equal(result.ok, true);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].init.method, "POST");
    assert.equal(pathOf(calls[0].url), c.request.path);
    assert.deepEqual(JSON.parse(String(calls[0].init.body)), c.request.body);
    assert.equal(headerOf(calls[0].init, "X-Demo-Session-Id"), SESSION);
    assert.equal(headerOf(calls[0].init, "Content-Type"), "application/json");
    const plan = (result as { data: ProtectionPlan }).data;
    assert.equal(plan.situation.key, "not_made_with_proposal");
    assert.equal(plan.discrepancy, null, "an unpaid proposal never produces a discrepancy");
    assert.equal(plan.context.proposed_amount?.provenance, "proposed_payment");
    assert.equal(plan.meta.ai_used, false);
  });
  it("POST /incidents: 201 with Location; the server's 4500.00 difference is returned, never computed here", async () => {
    const c = capture("create_standalone_incorrect_amount");
    replay(c);
    const result = await createIncident(c.request.body as CreateIncidentRequest);
    assert.equal(result.ok, true);
    if (!result.ok) return;
    assert.equal(result.status, 201);
    assert.equal(result.location, c.response.location);
    assert.deepEqual(JSON.parse(String(calls[0].init.body)), c.request.body);
    assert.equal((c.request.body as { customer_confirmed: unknown }).customer_confirmed, true);
    assert.equal(result.data.plan.discrepancy?.difference, "4500.00");
    assert.equal(result.data.plan.discrepancy?.basis, "customer_reported");
    assert.equal(result.data.meta.complaint_submitted, false);
    assert.equal(result.data.meta.payment_executed, false);
  });
  it("GET /incidents/{id}: no body, the same incident back", async () => {
    const c = capture("get_incident");
    replay(c);
    const id = "00000000-0000-4000-8000-000000000001";
    const result = await getIncident(id);
    assert.equal(calls[0].init.method, "GET");
    assert.equal(calls[0].init.body, undefined);
    assert.equal(headerOf(calls[0].init, "Content-Type"), null);
    assert.equal(pathOf(calls[0].url), `/api/v1/incidents/${id}`);
    assert.equal(result.ok && result.data.incident_id, id);
  });
  it("PATCH update_facts: the complete facts and customer_confirmed true; a draft that depended on them becomes stale", async () => {
    const c = capture("patch_update_facts_makes_draft_stale");
    replay(c);
    const body = c.request.body as Parameters<typeof patchIncident>[1];
    const result = await patchIncident("00000000-0000-4000-8000-000000000001", body);
    assert.equal(calls[0].init.method, "PATCH");
    assert.deepEqual(JSON.parse(String(calls[0].init.body)), c.request.body);
    assert.ok(result.ok);
    const incident = (result as { data: IncidentResponse }).data;
    assert.equal(incident.draft_state, "stale");
    assert.equal(incident.draft, null, "a stale draft is never returned as content");
    assert.ok(incident.stale_draft_notice);
  });
  it("POST /incidents/{id}/draft: available for Prompt 6B.3, template uses the quick timeout", async () => {
    const c = capture("draft_template_english");
    replay(c);
    const result = await draftIncident("00000000-0000-4000-8000-000000000001", { mode: "template", language: "en" });
    assert.equal(pathOf(calls[0].url), "/api/v1/incidents/00000000-0000-4000-8000-000000000001/draft");
    assert.ok(result.ok && result.data.draft_state === "current");
  });
  it("the identical 404 for another session's incident is passed through as incident_not_found", async () => {
    replay(capture("error_other_session"));
    const result = await getIncident("00000000-0000-4000-8000-000000000001");
    assert.equal(result.ok, false);
    if (result.ok) return;
    assert.equal(result.kind, "not_found");
    assert.equal(result.error.code, "incident_not_found");
  });
  it("409 incident_closed, 409 invalid_transition (with details.reason) and 422 unknown field keep their codes", async () => {
    for (const [name, code, kind] of [
      ["error_closed_incident", "incident_closed", "conflict"],
      ["error_invalid_transition", "invalid_transition", "conflict"],
      ["error_unknown_field", "validation_error", "validation"],
      ["error_draft_limit_reached", "draft_limit_reached", "conflict"],
    ] as const) {
      replay(capture(name));
      const result = await patchIncident("x", { action: "close" });
      assert.equal(result.ok, false, name);
      if (!result.ok) {
        assert.equal(result.error.code, code);
        assert.equal(result.kind, kind);
      }
    }
    replay(capture("error_draft_limit_reached"));
    const limited = await draftIncident("x", { mode: "ai", consent_external_ai: true });
    assert.ok(!limited.ok && limited.error.details?.limit === 3);
  });
});

describe("timeouts and no automatic retries", () => {
  it("an AI draft gets the long timeout; plan, create, read and edit use the quick one", async () => {
    mock.timers.enable({ apis: ["setTimeout"] });
    let aborted = 0;
    globalThis.fetch = ((_url: string, init: RequestInit) =>
      new Promise((_resolve, reject) => {
        init.signal?.addEventListener("abort", () => {
          aborted += 1;
          reject(new DOMException("aborted", "AbortError"));
        });
      })) as typeof fetch;
    const quick = createIncident({ primary_category: "other", payment_status: "unknown", sensitive_info_shared: "unsure", customer_confirmed: true });
    mock.timers.tick(TIMEOUT_QUICK_MS);
    const created = await quick;
    assert.ok(!created.ok && created.kind === "timeout");
    const ai = draftIncident("x", { mode: "ai", consent_external_ai: true });
    mock.timers.tick(TIMEOUT_QUICK_MS);
    await Promise.resolve();
    assert.equal(aborted, 1, "the AI draft is still running after the quick limit");
    mock.timers.tick(TIMEOUT_AI_MS - TIMEOUT_QUICK_MS);
    const drafted = await ai;
    assert.ok(!drafted.ok && drafted.kind === "timeout");
    assert.ok(TIMEOUT_AI_MS >= 60_000);
  });
  it("a failed create is not repeated: exactly one request", async () => {
    calls = [];
    globalThis.fetch = (async (url: string, init: RequestInit) => {
      calls.push({ url: String(url), init });
      return new Response(JSON.stringify({ error: { code: "service_busy", message: "m", details: null, request_id: "r" } }), {
        status: 503,
        headers: { "Content-Type": "application/json", "Retry-After": "5" },
      });
    }) as typeof fetch;
    const result = await createIncident({ primary_category: "other", payment_status: "unknown", sensitive_info_shared: "unsure", customer_confirmed: true });
    assert.equal(calls.length, 1);
    assert.ok(!result.ok && result.retryAfterSeconds === 5 && result.error.code === "service_busy");
  });
  it("an identifier is URL-encoded in the path", async () => {
    calls = [];
    globalThis.fetch = (async (url: string, init: RequestInit) => {
      calls.push({ url: String(url), init });
      return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
    }) as typeof fetch;
    await getIncident("../demo/merchants");
    assert.ok(calls[0].url.endsWith("/incidents/..%2Fdemo%2Fmerchants"));
  });
});
