import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, it } from "node:test";
import { COPY } from "./copy.ts";
import { INCIDENT_COPY } from "./incidentCopy.ts";
import {
  asksIntendedAmount,
  asksReportedAmount,
  buildFacts,
  checkIncidentDate,
  EMPTY_INTAKE,
  factsKey,
  incidentDateBounds,
  indiaToday,
  intakeFromIncident,
  isClosed,
  linkFromIncident,
  MAX_DESCRIPTION_CHARS,
  planIncidentError,
  problemsAllowed,
  safePhoneHref,
  safeResourceUrl,
  toggle,
  withPaymentStatus,
  withSensitive,
  type IntakeState,
} from "./incidentFacts.ts";
import {
  CUSTOMER_PROBLEMS,
  INCIDENT_CATEGORIES,
  INCIDENT_STATUSES,
  NEEDS_INFO,
  PAYMENT_METHODS,
  PAYMENT_STATUSES,
  SENSITIVE_SHARING,
  SHARED_INFO_TYPES,
  type IncidentResponse,
} from "./incidentTypes.ts";
import type { ApiResult, ErrorKind } from "./kavach.ts";
import { formatMoneyDisplay } from "./money.ts";

const NOW = Date.parse("2026-12-15T10:00:00Z");
const opts = { language: "en" as const, link: null, nowMs: NOW };
const paid: IntakeState = {
  ...EMPTY_INTAKE,
  paymentStatus: "made_by_customer",
  category: "incorrect_amount",
  problems: ["wrong_amount"],
  sensitive: "no",
  reportedAmount: "4,999",
  intendedAmount: "499",
  paymentMethod: "upi",
};

describe("building the facts payload", () => {
  it("paid 4,999 for 499: exact decimal strings, nothing else computed", () => {
    const built = buildFacts(paid, opts);
    assert.ok(built.ok);
    if (!built.ok) return;
    assert.equal(built.facts.reported_amount, "4999.00");
    assert.equal(built.facts.intended_amount, "499.00");
    assert.equal(built.facts.payment_status, "made_by_customer");
    assert.equal(built.facts.currency, "INR");
    assert.ok(!("difference" in built.facts) && !("customer_confirmed" in built.facts));
  });
  it("Indian and Western grouping are accepted, 499,00 and 1.234 are refused (no silent reinterpretation)", () => {
    assert.ok(buildFacts({ ...paid, reportedAmount: "1,00,000" }, opts).ok);
    assert.ok(buildFacts({ ...paid, reportedAmount: "12,34,567.89" }, opts).ok);
    const bad = buildFacts({ ...paid, reportedAmount: "499,00", intendedAmount: "1.234" }, opts);
    assert.deepEqual(bad, { ok: false, problems: { reportedAmount: "grouping", intendedAmount: "decimals" } });
  });
  it("an unpaid customer sends no paid or intended amount, even if one was typed earlier", () => {
    const changed = withPaymentStatus(paid, "not_made");
    assert.equal(changed.reportedAmount, "");
    assert.equal(changed.intendedAmount, "");
    assert.deepEqual(changed.problems, [], "wrong_amount needs a payment made by the customer");
    const built = buildFacts({ ...changed, reportedAmount: "4999" }, opts);
    assert.ok(built.ok && built.facts.reported_amount === null && built.facts.intended_amount === null);
  });
  it("'not sure' never implies money moved", () => {
    const unknown = withPaymentStatus(paid, "unknown");
    const built = buildFacts(unknown, opts);
    assert.ok(built.ok);
    if (built.ok) {
      assert.equal(built.facts.payment_status, "unknown");
      assert.equal(built.facts.reported_amount, null);
      assert.equal(built.facts.intended_amount, null);
    }
    assert.equal(asksReportedAmount("unknown"), false);
    assert.equal(asksReportedAmount(null), false);
  });
  it("an unauthorised payment may report a paid amount but not an intended one", () => {
    const changed = withPaymentStatus(paid, "made_without_customer_authorisation");
    assert.equal(changed.reportedAmount, "4,999");
    assert.equal(changed.intendedAmount, "");
    assert.equal(asksIntendedAmount("made_without_customer_authorisation"), false);
  });
  it("problems follow the backend's contradiction rules", () => {
    assert.deepEqual(problemsAllowed("not_made"), ["impersonation", "suspicious_request"]);
    assert.deepEqual(problemsAllowed("unknown"), ["impersonation", "suspicious_request"]);
    assert.ok(problemsAllowed("made_by_customer").includes("duplicate_payment"));
    assert.ok(!problemsAllowed("made_by_customer").includes("unrecognised_transaction"));
    assert.deepEqual(problemsAllowed("made_without_customer_authorisation"), ["unrecognised_transaction", "impersonation", "suspicious_request"]);
    const built = buildFacts({ ...paid, paymentStatus: "not_made", problems: ["wrong_amount", "impersonation"] }, opts);
    assert.ok(built.ok && JSON.stringify(built.facts.reported_problems) === '["impersonation"]');
  });
  it("shared information types are dropped unless the answer is yes; values are never collected", () => {
    const yes = withSensitive({ ...paid, sharedTypes: [] }, "yes");
    const withTypes = { ...yes, sharedTypes: toggle(toggle(yes.sharedTypes, "otp"), "upi_pin") };
    assert.deepEqual(withTypes.sharedTypes, ["otp", "upi_pin"]);
    assert.deepEqual(withSensitive(withTypes, "unsure").sharedTypes, []);
    const built = buildFacts(withTypes, opts);
    assert.ok(built.ok && JSON.stringify(built.facts.shared_info_types) === '["otp","upi_pin"]');
    const keys = Object.keys(EMPTY_INTAKE).join(",");
    assert.doesNotMatch(keys, /otp|pin|password|cvv/i, "no field can hold a secret value");
  });
  it("a linked start keeps both identifiers; an assessment is never sent without its analysis", () => {
    const linked = buildFacts(paid, { ...opts, link: { analysisId: "a", assessmentId: "b" } });
    assert.ok(linked.ok && linked.facts.analysis_id === "a" && linked.facts.assessment_id === "b");
    const standalone = buildFacts(paid, opts);
    assert.ok(standalone.ok && standalone.facts.analysis_id === null && standalone.facts.assessment_id === null);
  });
  it("the description is refused above the limit instead of being cut", () => {
    const long = buildFacts({ ...paid, description: "a".repeat(MAX_DESCRIPTION_CHARS + 1) }, opts);
    assert.deepEqual(long, { ok: false, problems: { description: "too_long" } });
    assert.ok(buildFacts({ ...paid, description: "a".repeat(MAX_DESCRIPTION_CHARS) }, opts).ok);
    const empty = buildFacts({ ...paid, description: "   " }, opts);
    assert.ok(empty.ok && empty.facts.description === null);
  });
  it("factsKey changes with any fact, so an old plan is never shown against new answers", () => {
    const a = buildFacts(paid, opts);
    const b = buildFacts({ ...paid, reportedAmount: "5,999" }, opts);
    assert.ok(a.ok && b.ok);
    if (a.ok && b.ok) {
      assert.notEqual(factsKey(a.facts), factsKey(b.facts));
      assert.equal(factsKey(a.facts), factsKey({ ...a.facts }));
    }
  });
});

describe("India calendar dates", () => {
  it("uses the India date, not the UTC date, around midnight", () => {
    // 20:00 UTC on 14 Dec is 01:30 on 15 Dec in India.
    const lateUtc = Date.parse("2026-12-14T20:00:00Z");
    assert.equal(indiaToday(lateUtc), "2026-12-15");
    assert.equal(checkIncidentDate("2026-12-15", lateUtc), null, "today in India is valid even though UTC is still the 14th");
    assert.equal(checkIncidentDate("2026-12-16", lateUtc), "future");
    assert.equal(indiaToday(Date.parse("2026-12-14T18:29:59Z")), "2026-12-14");
    assert.equal(indiaToday(Date.parse("2026-12-14T18:30:00Z")), "2026-12-15");
  });
  it("accepts up to 366 days back and refuses older or malformed dates", () => {
    const { min, max } = incidentDateBounds(NOW);
    assert.equal(max, "2026-12-15");
    assert.equal(min, "2025-12-14");
    assert.equal(checkIncidentDate(min, NOW), null);
    assert.equal(checkIncidentDate("2025-12-13", NOW), "too_old");
    assert.equal(checkIncidentDate("15/12/2026", NOW), "format");
    assert.equal(checkIncidentDate("", NOW), null);
  });
});

const EXAMPLES = new URL("../../../docs/examples/incidents/api/", import.meta.url);
const have = fs.existsSync(EXAMPLES);
const body = (name: string) => JSON.parse(fs.readFileSync(new URL(`${name}.json`, EXAMPLES), "utf8")).response.body as IncidentResponse;

describe("incidents from the committed captures", { skip: !have && "examples not present" }, () => {
  it("editing starts from the server's facts and keeps the link", () => {
    const linked = body("create_linked_unpaid_request");
    const form = intakeFromIncident(linked);
    assert.equal(form.paymentStatus, "not_made");
    assert.equal(form.reportedAmount, "");
    assert.deepEqual(linkFromIncident(linked), { analysisId: linked.facts.analysis_id, assessmentId: linked.facts.assessment_id });
    const rebuilt = buildFacts(form, { language: linked.language, link: linkFromIncident(linked), nowMs: NOW });
    assert.ok(rebuilt.ok && rebuilt.facts.analysis_id === linked.facts.analysis_id);
  });
  it("an unpaid linked incident has no discrepancy and no paid amount", () => {
    const linked = body("create_linked_unpaid_request");
    assert.equal(linked.plan.discrepancy, null);
    assert.equal(linked.facts.reported_amount, null);
  });
  it("the reported difference is shown exactly as the server computed it", () => {
    const created = body("create_standalone_incorrect_amount");
    assert.equal(formatMoneyDisplay(created.plan.discrepancy!.difference, "INR"), "₹4,500");
    assert.equal(created.plan.discrepancy!.basis, "customer_reported");
  });
  it("closed incidents are read-only; stale drafts carry no draft text", () => {
    assert.equal(isClosed(body("patch_close")), true);
    assert.equal(isClosed(body("get_incident")), false);
    const stale = body("get_incident_with_stale_draft");
    assert.equal(stale.draft_state, "stale");
    assert.equal(stale.draft, null);
  });
  it("every resource the server returns passes the link check, and none is pending or superseded", () => {
    for (const name of fs.readdirSync(EXAMPLES)) {
      const response = JSON.parse(fs.readFileSync(new URL(name, EXAMPLES), "utf8")).response.body;
      const plan = response?.plan ?? (response?.actions ? response : null);
      for (const resource of plan?.resources ?? []) {
        assert.equal(resource.verification, "verified", name);
        if (resource.url) assert.ok(safeResourceUrl(resource.url), `${name}: ${resource.url}`);
        if (resource.phone) assert.equal(safePhoneHref(resource.phone), `tel:${resource.phone}`);
      }
      for (const action of plan?.actions ?? []) {
        for (const id of action.resource_ids) {
          assert.ok(plan.resources.some((r: { id: string }) => r.id === id), `${name}: action ${action.code} cites ${id}`);
        }
      }
    }
  });
});

describe("official resource links", () => {
  it("allows https links to the registry's official hosts only", () => {
    assert.equal(safeResourceUrl("https://www.cybercrime.gov.in/"), "https://www.cybercrime.gov.in/");
    assert.equal(safeResourceUrl("https://paytm.com/support/upi/how-to-raise-upi-complaint-paytm"), "https://paytm.com/support/upi/how-to-raise-upi-complaint-paytm");
    assert.ok(safeResourceUrl("https://www.rbi.org.in/x.pdf"));
  });
  it("refuses other schemes, credentials, look-alike hosts and junk", () => {
    for (const url of [
      "http://www.cybercrime.gov.in/",
      "javascript:alert(1)",
      "data:text/html,hi",
      "https://user:pass@sancharsaathi.gov.in/",
      "https://gov.in.example.com/",
      "https://evilpaytm.com/",
      "https://paytm.com.evil.io/",
      "not a url",
      "",
    ]) {
      assert.equal(safeResourceUrl(url), null, url);
    }
    assert.equal(safeResourceUrl(null), null);
  });
  it("phone links only for digit-only numbers", () => {
    assert.equal(safePhoneHref("1930"), "tel:1930");
    assert.equal(safePhoneHref("+91 1930"), null);
    assert.equal(safePhoneHref("1930;ext"), null);
    assert.equal(safePhoneHref(null), null);
  });
});

function failure(kind: ErrorKind, code: string, retryAfterSeconds: number | null = null) {
  return { ok: false, status: 0, kind, retryAfterSeconds, error: { code, message: "m", details: null, request_id: "r" } } as Extract<ApiResult<unknown>, { ok: false }>;
}

describe("incident error handling", () => {
  it("missing, expired and another session's incident are one case, and the incident is forgotten", () => {
    const plan = planIncidentError(failure("not_found", "incident_not_found"), "get");
    assert.equal(plan.effect, "incident_gone");
    assert.equal(plan.message, "incidentNotFound");
  });
  it("a gone source offers the standalone path", () => {
    assert.equal(planIncidentError(failure("not_found", "analysis_not_found"), "create").effect, "source_gone");
    assert.equal(planIncidentError(failure("not_found", "assessment_not_found"), "plan").effect, "source_gone");
  });
  it("a timed-out create is an unknown outcome and is never repeated; a timed-out edit is read back", () => {
    const create = planIncidentError(failure("timeout", "client_timeout"), "create");
    assert.deepEqual([create.message, create.effect, create.outcomeUnknown], ["createTimeout", "stay", true]);
    const update = planIncidentError(failure("timeout", "client_timeout"), "update");
    assert.deepEqual([update.message, update.effect, update.outcomeUnknown], ["updateTimeout", "reload", true]);
  });
  it("closed and invalid transitions re-read the incident", () => {
    assert.equal(planIncidentError(failure("conflict", "incident_closed"), "update").effect, "reload");
    assert.equal(planIncidentError(failure("conflict", "invalid_transition"), "update").effect, "reload");
  });
  it("storage trouble honours Retry-After and re-checks readiness", () => {
    const plan = planIncidentError(failure("unavailable", "database_unavailable", 4), "create");
    assert.equal(plan.waitSeconds, 4);
    assert.equal(plan.backendTrouble, true);
    assert.equal(plan.outcomeUnknown, true);
  });
  it("a cancelled request shows nothing", () => {
    assert.equal(planIncidentError(failure("aborted", "client_aborted"), "plan").effect, "none");
  });
});

describe("English and Hindi incident copy", () => {
  const keys = (value: unknown, prefix = ""): string[] =>
    value && typeof value === "object" && !Array.isArray(value)
      ? Object.entries(value).flatMap(([key, inner]) => [`${prefix}${key}`, ...keys(inner, `${prefix}${key}.`)])
      : [];
  const DEVANAGARI = /[\u0900-\u097F]/;
  it("both languages have exactly the same keys", () => {
    assert.deepEqual(keys(INCIDENT_COPY.hi).sort(), keys(INCIDENT_COPY.en).sort());
  });
  it("every backend enum has a label in both languages (no raw values on screen)", () => {
    for (const lang of ["en", "hi"] as const) {
      const t = INCIDENT_COPY[lang];
      for (const v of PAYMENT_STATUSES) assert.ok(t.status.options[v].label);
      for (const v of INCIDENT_CATEGORIES) assert.ok(t.category.options[v].label);
      for (const v of CUSTOMER_PROBLEMS) assert.ok(t.category.problems[v]);
      for (const v of SENSITIVE_SHARING) assert.ok(t.sensitive.options[v].label);
      for (const v of SHARED_INFO_TYPES) assert.ok(t.sensitive.types[v]);
      for (const v of PAYMENT_METHODS) assert.ok(t.details.methods[v]);
      for (const v of INCIDENT_STATUSES) assert.ok(t.overview.status[v]);
      for (const v of NEEDS_INFO) assert.ok(t.plan.needs[v]);
    }
    assert.match(INCIDENT_COPY.hi.status.options.not_made.label, DEVANAGARI);
    assert.match(INCIDENT_COPY.hi.overview.heading, DEVANAGARI);
  });
  it("no claim of fraud established, money recovered, refunds, contact, filing or a real reference", () => {
    const flatten = (value: unknown): string[] =>
      typeof value === "string" ? [value] : typeof value === "function" ? [String((value as (...a: unknown[]) => unknown)("X", "Y"))] : value && typeof value === "object" ? Object.values(value).flatMap(flatten) : [];
    const sentences = [...flatten(INCIDENT_COPY.en), ...flatten(COPY.en.home)].flatMap((text) => text.split(/[.:]/));
    const banned = /\b(fraud (was |has been )?(confirmed|detected|established)|money (was |has been )?recovered|refund (is )?guaranteed|complaint (was |has been )?(filed|submitted)|we (have )?(contacted|blocked|frozen)|funds (blocked|frozen)|verified transaction|scam|stolen)\b/i;
    for (const sentence of sentences) {
      assert.doesNotMatch(sentence, banned, sentence);
      if (/\b(not|no|never|cannot|nothing|does not|isn't)\b/i.test(sentence)) continue;
      assert.doesNotMatch(sentence, /\b(complaint number|bank (was|has been) (contacted|informed)|guaranteed|verified)\b/i, sentence);
    }
  });
  it("new session copy does not claim the server deletes records", () => {
    assert.match(COPY.en.reset.body, /not deleted/);
    assert.match(COPY.hi.reset.body, /मिटाए नहीं जाते/);
    assert.doesNotMatch(COPY.en.leave.body, /Nothing is saved/);
  });
  it("the home page describes help and complaint drafts as available, with no 'coming next' labels", () => {
    assert.ok(!("helpUnavailable" in COPY.en.home));
    for (const lang of ["en", "hi"] as const) {
      assert.ok(!("partlyAvailable" in COPY[lang].home));
      assert.ok(!("comingNext" in COPY[lang].home));
    }
    assert.equal(COPY.en.home.resolve.body, "Prepare a complaint draft and keep track of the steps you report.");
    assert.doesNotMatch(COPY.en.home.resolve.body, /coming next|submit|money back|guarantee|bank-verified/i);
  });
});
