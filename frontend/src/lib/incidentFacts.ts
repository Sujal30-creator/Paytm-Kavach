import type { ApiResult } from "./kavach.ts";
import { normalizeInrInput, type MoneyInputReason } from "./money.ts";
import type {
  CustomerFacts,
  CustomerProblem,
  IncidentCategory,
  IncidentResponse,
  PaymentMethod,
  PaymentStatus,
  SensitiveSharing,
  SharedInfoType,
} from "./incidentTypes.ts";
import type { Language } from "./types";

/**
 * The incident intake form and the facts it sends.
 *
 * This module does not decide anything about the incident: the server classifies it, builds the plan and computes
 * any difference between the amounts. It only keeps the payload consistent with the input rules in
 * `CustomerFacts` (backend/app/schemas/incident.py), so a customer never sends a combination the server would
 * reject: a reported amount without a made payment, a problem that needs another payment status, information types
 * without "yes", an assessment without its analysis.
 */

/** Backend default for MAX_INCIDENT_DESCRIPTION_CHARS. Longer text is refused here instead of being cut. */
export const MAX_DESCRIPTION_CHARS = 500;
/** The server accepts an incident date up to 366 days before the India calendar date. */
export const MAX_INCIDENT_AGE_DAYS = 366;
const IST_OFFSET_MS = (5 * 60 + 30) * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

export interface IntakeState {
  paymentStatus: PaymentStatus | null;
  category: IncidentCategory | null;
  problems: CustomerProblem[];
  sensitive: SensitiveSharing | null;
  sharedTypes: SharedInfoType[];
  /** Exactly what the customer typed. Parsed only when the facts are built. */
  reportedAmount: string;
  intendedAmount: string;
  paymentMethod: PaymentMethod;
  incidentDate: string;
  description: string;
}

export const EMPTY_INTAKE: IntakeState = {
  paymentStatus: null,
  category: null,
  problems: [],
  sensitive: null,
  sharedTypes: [],
  reportedAmount: "",
  intendedAmount: "",
  paymentMethod: "unknown",
  incidentDate: "",
  description: "",
};

export interface IncidentLink {
  analysisId: string;
  assessmentId: string | null;
}

const MADE: readonly PaymentStatus[] = ["made_by_customer", "made_without_customer_authorisation"];

export function paymentWasMade(status: PaymentStatus | null): boolean {
  return status !== null && MADE.includes(status);
}

/** The amount the customer says left their account. Only asked when they say a payment was made. */
export function asksReportedAmount(status: PaymentStatus | null): boolean {
  return paymentWasMade(status);
}

/** The amount they meant to pay. Only meaningful when they made the payment themselves. */
export function asksIntendedAmount(status: PaymentStatus | null): boolean {
  return status === "made_by_customer";
}

/** Which problems the server accepts with this payment status (schema rule `_no_contradictions`). */
export function problemsAllowed(status: PaymentStatus | null): CustomerProblem[] {
  const always: CustomerProblem[] = ["impersonation", "suspicious_request"];
  if (status === "made_by_customer") return ["wrong_amount", "wrong_recipient", "duplicate_payment", ...always];
  if (status === "made_without_customer_authorisation") return ["unrecognised_transaction", ...always];
  return always;
}

/**
 * Change the payment status and drop whatever no longer applies. A reported amount never survives into "not paid"
 * or "not sure", and an intended amount never survives into an unauthorised payment.
 */
export function withPaymentStatus(state: IntakeState, status: PaymentStatus): IntakeState {
  const allowed = problemsAllowed(status);
  return {
    ...state,
    paymentStatus: status,
    problems: state.problems.filter((problem) => allowed.includes(problem)),
    reportedAmount: asksReportedAmount(status) ? state.reportedAmount : "",
    intendedAmount: asksIntendedAmount(status) ? state.intendedAmount : "",
  };
}

export function withSensitive(state: IntakeState, sensitive: SensitiveSharing): IntakeState {
  return { ...state, sensitive, sharedTypes: sensitive === "yes" ? state.sharedTypes : [] };
}

export function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((item) => item !== value) : [...list, value];
}

/** The calendar date in India, which is what the server compares an incident date with. */
export function indiaToday(nowMs: number): string {
  return new Date(nowMs + IST_OFFSET_MS).toISOString().slice(0, 10);
}

export function incidentDateBounds(nowMs: number): { min: string; max: string } {
  const max = indiaToday(nowMs);
  const min = new Date(Date.parse(`${max}T00:00:00Z`) - MAX_INCIDENT_AGE_DAYS * DAY_MS).toISOString().slice(0, 10);
  return { min, max };
}

export type DateProblem = "format" | "future" | "too_old";

/** Mirrors the server's date window so the customer hears about it first. The server still decides. */
export function checkIncidentDate(value: string, nowMs: number): DateProblem | null {
  if (!value) return null;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || Number.isNaN(Date.parse(`${value}T00:00:00Z`))) return "format";
  const { min, max } = incidentDateBounds(nowMs);
  if (value > max) return "future";
  if (value < min) return "too_old";
  return null;
}

export function countChars(text: string): number {
  return [...text].length;
}

export interface FactProblems {
  reportedAmount?: MoneyInputReason;
  intendedAmount?: MoneyInputReason;
  incidentDate?: DateProblem;
  description?: "too_long";
}

export type BuiltFacts = { ok: true; facts: CustomerFacts } | { ok: false; problems: FactProblems };

/**
 * The facts sent to the plan, to creation and to an edit. Amounts go through the same strict parser as the payment
 * screen. Empty optional fields are sent as null, so an edit (which replaces every fact) clears them on the server.
 */
export function buildFacts(state: IntakeState, options: { language: Language; link: IncidentLink | null; nowMs: number }): BuiltFacts {
  const problems: FactProblems = {};
  const amount = (text: string, key: "reportedAmount" | "intendedAmount", asked: boolean): string | null => {
    if (!asked || !text.trim()) return null;
    const parsed = normalizeInrInput(text);
    if (!parsed.ok) {
      problems[key] = parsed.reason;
      return null;
    }
    return parsed.normalized;
  };
  const reported = amount(state.reportedAmount, "reportedAmount", asksReportedAmount(state.paymentStatus));
  const intended = amount(state.intendedAmount, "intendedAmount", asksIntendedAmount(state.paymentStatus));
  const dateProblem = checkIncidentDate(state.incidentDate, options.nowMs);
  if (dateProblem) problems.incidentDate = dateProblem;
  if (countChars(state.description) > MAX_DESCRIPTION_CHARS) problems.description = "too_long";
  if (Object.keys(problems).length > 0) return { ok: false, problems };
  const allowed = problemsAllowed(state.paymentStatus);
  const facts: CustomerFacts = {
    primary_category: state.category,
    payment_status: state.paymentStatus ?? "unknown",
    sensitive_info_shared: state.sensitive ?? "unsure",
    shared_info_types: state.sensitive === "yes" ? state.sharedTypes : [],
    reported_problems: state.problems.filter((problem) => allowed.includes(problem)),
    reported_amount: reported,
    intended_amount: intended,
    currency: "INR",
    payment_method: state.paymentMethod,
    incident_date: state.incidentDate || null,
    description: state.description.trim() ? state.description : null,
    analysis_id: options.link?.analysisId ?? null,
    assessment_id: options.link?.analysisId ? (options.link.assessmentId ?? null) : null,
    language: options.language,
  };
  return { ok: true, facts };
}

/** A stable key for "the facts this plan was made for". A plan is never shown against different facts. */
export function factsKey(facts: CustomerFacts): string {
  return JSON.stringify(facts, Object.keys(facts).sort());
}

/** The editable form for an existing incident, from the server's confirmed facts. */
export function intakeFromIncident(incident: IncidentResponse): IntakeState {
  const facts = incident.facts;
  return {
    paymentStatus: facts.payment_status ?? "unknown",
    category: facts.primary_category ?? null,
    problems: facts.reported_problems ?? [],
    sensitive: facts.sensitive_info_shared ?? "unsure",
    sharedTypes: facts.shared_info_types ?? [],
    reportedAmount: facts.reported_amount ?? "",
    intendedAmount: facts.intended_amount ?? "",
    paymentMethod: facts.payment_method ?? "unknown",
    incidentDate: facts.incident_date ?? "",
    description: facts.description ?? "",
  };
}

/** The link an incident was created with, so an edit keeps it (update_facts replaces every field). */
export function linkFromIncident(incident: IncidentResponse): IncidentLink | null {
  return incident.facts.analysis_id
    ? { analysisId: incident.facts.analysis_id, assessmentId: incident.facts.assessment_id ?? null }
    : null;
}

export function isClosed(incident: IncidentResponse): boolean {
  return incident.status === "closed_by_customer";
}

// ---- official resources -------------------------------------------------------------------------------------

/**
 * Hosts the backend's verified registry uses (`backend/app/core/protection_resources.json`). This is not a second
 * registry: the URLs and phone numbers always come from the API. It only stops the page from opening anything else
 * (another scheme, embedded credentials, a host outside these official domains) if a response were ever wrong.
 */
const ALLOWED_HOST_SUFFIXES = ["gov.in", "rbi.org.in", "paytm.com"];

export function safeResourceUrl(url: string | null): string | null {
  if (!url) return null;
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return null;
  }
  if (parsed.protocol !== "https:" || parsed.username || parsed.password) return null;
  const host = parsed.hostname.toLowerCase();
  const allowed = ALLOWED_HOST_SUFFIXES.some((suffix) => host === suffix || host.endsWith(`.${suffix}`));
  return allowed ? parsed.toString() : null;
}

/** A tel: link only for a phone made of digits (the registry rule). */
export function safePhoneHref(phone: string | null): string | null {
  if (!phone || !/^\d{3,15}$/.test(phone)) return null;
  return `tel:${phone}`;
}

export function hostOf(url: string): string {
  return new URL(url).hostname;
}

// ---- errors --------------------------------------------------------------------------------------------------

export type IncidentOperation = "plan" | "create" | "get" | "update";

export type IncidentErrorMessage =
  | "incidentNotFound"
  | "sourceNotFound"
  | "incidentClosed"
  | "invalidTransition"
  | "validation"
  | "invalidSession"
  | "createTimeout"
  | "updateTimeout"
  | "timeout"
  | "unavailable"
  | "busy"
  | "rateLimited"
  | "tooLarge"
  | "unexpected";

/**
 * - stay: keep the screen and everything typed.
 * - incident_gone: the incident is missing, expired or another session's (all identical). Forget it.
 * - source_gone: the earlier analysis or assessment is gone. Offer the standalone path, keep the answers.
 * - reload: re-read the incident before offering anything (closed, invalid transition, unknown outcome of an edit).
 * - none: the request was cancelled on purpose.
 */
export type IncidentErrorEffect = "stay" | "incident_gone" | "source_gone" | "reload" | "none";

export interface IncidentErrorPlan {
  message: IncidentErrorMessage | null;
  effect: IncidentErrorEffect;
  waitSeconds: number | null;
  backendTrouble: boolean;
  /** The server may or may not have applied the change. Said honestly, and nothing is repeated. */
  outcomeUnknown: boolean;
}

type Failure = Extract<ApiResult<unknown>, { ok: false }>;

function errorPlan(message: IncidentErrorMessage | null, effect: IncidentErrorEffect, extra: Partial<IncidentErrorPlan> = {}): IncidentErrorPlan {
  return { message, effect, waitSeconds: null, backendTrouble: false, outcomeUnknown: false, ...extra };
}

export function planIncidentError(failure: Failure, operation: IncidentOperation): IncidentErrorPlan {
  if (failure.kind === "aborted") return errorPlan(null, "none");
  switch (failure.error.code) {
    case "incident_not_found":
      return errorPlan("incidentNotFound", "incident_gone");
    case "analysis_not_found":
    case "assessment_not_found":
      return errorPlan("sourceNotFound", "source_gone");
    case "incident_closed":
      return errorPlan("incidentClosed", "reload");
    case "invalid_transition":
      return errorPlan("invalidTransition", "reload");
    case "invalid_session":
      return errorPlan("invalidSession", "stay");
    case "validation_error":
      return errorPlan("validation", "stay");
    case "payload_too_large":
      return errorPlan("tooLarge", "stay");
    case "database_unavailable":
    case "service_busy":
      // Storage may have accepted a write before failing. For a change, read the incident back first.
      return errorPlan("busy", operation === "update" ? "reload" : "stay", {
        waitSeconds: failure.retryAfterSeconds,
        backendTrouble: true,
        outcomeUnknown: operation === "create" || operation === "update",
      });
    default:
      break;
  }
  switch (failure.kind) {
    case "timeout":
      if (operation === "create") return errorPlan("createTimeout", "stay", { outcomeUnknown: true });
      if (operation === "update") return errorPlan("updateTimeout", "reload", { outcomeUnknown: true });
      return errorPlan("timeout", "stay");
    case "rate_limited":
      return errorPlan("rateLimited", "stay", { waitSeconds: failure.retryAfterSeconds });
    case "network":
    case "unavailable":
      return errorPlan("unavailable", operation === "update" ? "reload" : "stay", {
        backendTrouble: true,
        waitSeconds: failure.retryAfterSeconds,
        outcomeUnknown: operation === "create" || operation === "update",
      });
    case "not_found":
      return errorPlan("incidentNotFound", operation === "plan" ? "source_gone" : "incident_gone");
    case "validation":
      return errorPlan("validation", "stay");
    case "too_large":
      return errorPlan("tooLarge", "stay");
    case "conflict":
      return errorPlan("invalidTransition", "reload");
    default:
      return errorPlan("unexpected", "stay");
  }
}

/** Field messages from a 422, keyed by the last part of the location (for example "body.reported_amount"). */
export function validationFields(failure: Failure): string[] {
  const fields = failure.error.details?.fields ?? [];
  return fields.map((field) => field.location.split(".").at(-1) ?? field.location);
}
