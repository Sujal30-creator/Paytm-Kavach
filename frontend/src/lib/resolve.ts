/**
 * RESOLVE (Prompt 6B.3): what the complaint-draft, review, external-submission and closure screens may offer, worked
 * out only from the server's incident record. Nothing here writes a complaint, decides staleness or computes money:
 * the server does all of that. These functions only read `status`, `draft_state`, `draft`, `ai_drafts`,
 * `external_submission` and `timeline`, and turn API failures into a plan the interface can follow honestly.
 */
import type { ApiResult } from "./kavach.ts";
import type { DraftRequest, DraftView, ExternalChannel, IncidentResponse, IncidentStatus, TimelineCode, TimelineEvent } from "./incidentTypes.ts";
import type { Language } from "./types.ts";

export const EXTERNAL_CHANNELS: readonly ExternalChannel[] = ["bank", "payment_app", "cybercrime_portal", "police", "rbi_complaint_portal", "other"];

/** Statuses from which the server accepts report_external_submission (docs/incident-api-integration.md 4.5). */
const REPORTABLE: readonly IncidentStatus[] = ["guidance_available", "draft_prepared", "customer_reviewed"];

// ---- how a draft was made -------------------------------------------------------------------------------------

/** Taken from `draft.generation.execution`, never guessed: a mock draft is never shown as live, nor live as template. */
export type DraftSource = "template" | "mock" | "live";
export function draftSource(draft: DraftView): DraftSource {
  return draft.generation.execution;
}

/**
 * What to tell the customer before an AI draft, from the backend's readiness answer. "unknown" when readiness could
 * not be read: the disclosure then assumes external processing may happen.
 */
export type AiDisclosure = "mock" | "live" | "unknown";
export function aiDisclosure(mode: "mock" | "live" | null | undefined): AiDisclosure {
  return mode === "mock" || mode === "live" ? mode : "unknown";
}

// ---- timeline ---------------------------------------------------------------------------------------------------

/** The latest event with this code, or null. Events are in the server's order (oldest first). */
export function lastEvent(incident: IncidentResponse, code: TimelineCode): TimelineEvent | null {
  for (let index = incident.timeline.length - 1; index >= 0; index -= 1) {
    if (incident.timeline[index].code === code) return incident.timeline[index];
  }
  return null;
}
function lastIndex(incident: IncidentResponse, code: TimelineCode): number {
  for (let index = incident.timeline.length - 1; index >= 0; index -= 1) {
    if (incident.timeline[index].code === code) return index;
  }
  return -1;
}

/**
 * The customer reviewed the draft that is current now: the server holds a current draft and its latest
 * draft_reviewed event comes after its latest draft_generated event. A review of an earlier (replaced) draft does
 * not count.
 */
export function currentDraftReviewed(incident: IncidentResponse): boolean {
  if (incident.draft_state !== "current" || !incident.draft) return false;
  const reviewed = lastIndex(incident, "draft_reviewed");
  return reviewed >= 0 && reviewed > lastIndex(incident, "draft_generated");
}

// ---- what can be offered ----------------------------------------------------------------------------------------

export interface ResolveCapabilities {
  closed: boolean;
  /** A draft (template or AI) may be requested: every status except closed. */
  canDraft: boolean;
  /** AI drafting may be offered: open, and the server reports AI drafts remaining. */
  canAi: boolean;
  aiExhausted: boolean;
  /** The server holds a current draft. A stale draft has no text and is never shown or copied as current. */
  hasCurrentDraft: boolean;
  stale: boolean;
  /** mark_reviewed is allowed only from draft_prepared with a current draft. */
  canReview: boolean;
  reviewed: boolean;
  canReport: boolean;
  reported: boolean;
  canClose: boolean;
  /** Copy is offered for a current draft, also when the incident is closed (the text stays readable). */
  canCopy: boolean;
  /** Generating now would replace a current draft: the customer is asked first. */
  replacesCurrent: boolean;
}

export function capabilities(incident: IncidentResponse): ResolveCapabilities {
  const closed = incident.status === "closed_by_customer";
  const hasCurrentDraft = incident.draft_state === "current" && incident.draft !== null;
  const aiExhausted = incident.ai_drafts.remaining <= 0;
  return {
    closed,
    canDraft: !closed,
    canAi: !closed && !aiExhausted,
    aiExhausted,
    hasCurrentDraft,
    stale: incident.draft_state === "stale",
    canReview: !closed && hasCurrentDraft && incident.status === "draft_prepared",
    reviewed: currentDraftReviewed(incident),
    canReport: REPORTABLE.includes(incident.status),
    reported: incident.external_submission !== null,
    canClose: !closed,
    canCopy: hasCurrentDraft,
    replacesCurrent: !closed && hasCurrentDraft,
  };
}

/** The one most useful next step, shown at the top of the incident page. */
export type NextAction = "prepare" | "prepare_again" | "review" | "use_draft" | "reported" | "closed";
export function nextAction(incident: IncidentResponse): NextAction {
  const can = capabilities(incident);
  if (can.closed) return "closed";
  if (can.reported) return "reported";
  if (can.stale) return "prepare_again";
  if (!can.hasCurrentDraft) return "prepare";
  if (can.canReview) return "review";
  return "use_draft";
}

// ---- progress -------------------------------------------------------------------------------------------------

export type StageKey = "recorded" | "guidance" | "draft" | "reviewed" | "external" | "closed";
export type StageState = "done" | "pending" | "attention";
export interface Stage {
  key: StageKey;
  state: StageState;
  /** The server's timestamp of the event behind this stage. Null when there is none: no time is invented. */
  at: string | null;
  /** For the draft stage: how the current draft was made. */
  source: DraftSource | null;
}

/**
 * The stages of the record, from the server's state and events. Not a strict sequence: a customer may report a
 * submission without a draft, or close at any time. Nothing is marked done because another stage is done.
 */
export function incidentStages(incident: IncidentResponse): Stage[] {
  const can = capabilities(incident);
  const drafted = lastEvent(incident, "draft_generated");
  const reviewed = lastEvent(incident, "draft_reviewed");
  const closedAt = lastEvent(incident, "incident_closed");
  return [
    { key: "recorded", state: "done", at: lastEvent(incident, "incident_created")?.at ?? incident.created_at, source: null },
    { key: "guidance", state: "done", at: null, source: null },
    {
      key: "draft",
      state: can.hasCurrentDraft ? "done" : can.stale ? "attention" : "pending",
      at: can.hasCurrentDraft ? (incident.draft?.generated_at ?? drafted?.at ?? null) : null,
      source: can.hasCurrentDraft && incident.draft ? draftSource(incident.draft) : null,
    },
    { key: "reviewed", state: can.reviewed ? "done" : "pending", at: can.reviewed ? (reviewed?.at ?? null) : null, source: null },
    {
      key: "external",
      state: incident.external_submission ? "done" : "pending",
      at: incident.external_submission?.reported_at ?? null,
      source: null,
    },
    { key: "closed", state: can.closed ? "done" : "pending", at: can.closed ? (closedAt?.at ?? null) : null, source: null },
  ];
}

// ---- requests ---------------------------------------------------------------------------------------------------

/**
 * The exact draft request body. An AI request is built only with the customer's consent for this request, and then
 * carries `consent_external_ai: true`. Without consent there is no AI request at all (null), never a silent template.
 */
export function draftRequest(mode: "template" | "ai", language: Language, consentForThisRequest: boolean): DraftRequest | null {
  if (mode === "template") return { mode: "template", language };
  if (consentForThisRequest !== true) return null;
  return { mode: "ai", language, consent_external_ai: true };
}

// ---- failures ---------------------------------------------------------------------------------------------------

export type ResolveErrorMessage =
  | "draftLimit"
  | "aiUnavailable"
  | "aiRateLimited"
  | "aiTimeout"
  | "aiInvalid"
  | "aiInputRejected"
  | "factsChanged"
  | "notAllowed"
  | "closed"
  | "busy"
  | "consentMissing"
  | "draftOutcomeUnknown"
  | "updateOutcomeUnknown"
  | "unavailable"
  | "validation"
  | "unexpected";

/**
 * - stay: show the message, keep the page.
 * - reload: read the incident back with GET before offering another change (the server state may have moved).
 * - incident_gone: missing, expired or another session's (identical on purpose).
 * - none: cancelled on purpose (the customer left or reset the session).
 */
export type ResolveEffect = "stay" | "reload" | "incident_gone" | "none";
export interface ResolveErrorPlan {
  message: ResolveErrorMessage | null;
  effect: ResolveEffect;
  waitSeconds: number | null;
  /** Offer "Create a standard draft" as the customer's own choice. Never sent automatically. */
  offerTemplate: boolean;
  /** An AI operation may have been counted: the allowance shown must come from a fresh GET. */
  allowanceMayHaveChanged: boolean;
  outcomeUnknown: boolean;
  backendTrouble: boolean;
}
type Failure = Extract<ApiResult<unknown>, { ok: false }>;
function plan(message: ResolveErrorMessage | null, effect: ResolveEffect, extra: Partial<ResolveErrorPlan> = {}): ResolveErrorPlan {
  return { message, effect, waitSeconds: null, offerTemplate: false, allowanceMayHaveChanged: false, outcomeUnknown: false, backendTrouble: false, ...extra };
}

/** A failed POST /draft. Branches on `error.code` (docs/incident-api-integration.md 7.1), then on the failure kind. */
export function planDraftError(failure: Failure, mode: "template" | "ai"): ResolveErrorPlan {
  if (failure.kind === "aborted") return plan(null, "none");
  const ai = mode === "ai";
  const aiFailed = (message: ResolveErrorMessage, extra: Partial<ResolveErrorPlan> = {}) =>
    plan(message, "reload", { offerTemplate: true, allowanceMayHaveChanged: true, ...extra });
  switch (failure.error.code) {
    case "incident_not_found":
      return plan(null, "incident_gone");
    case "incident_closed":
      return plan("closed", "reload");
    case "invalid_transition":
      return failure.error.details?.reason === "facts_changed_during_generation"
        ? plan("factsChanged", "reload", { allowanceMayHaveChanged: ai })
        : plan("notAllowed", "reload");
    case "draft_limit_reached":
      return plan("draftLimit", "reload", { offerTemplate: true });
    case "validation_error":
      // For an AI request the only expected 422 is missing consent: ask again, never resend by itself.
      return plan(ai ? "consentMissing" : "validation", "stay");
    case "ai_input_rejected":
      return aiFailed("aiInputRejected");
    case "ai_rate_limited":
    case "rate_limit_exceeded":
      return plan("aiRateLimited", "stay", { waitSeconds: failure.retryAfterSeconds, offerTemplate: ai });
    case "ai_timeout":
      return aiFailed("aiTimeout");
    case "ai_output_invalid":
      return aiFailed("aiInvalid");
    case "ai_provider_error":
    case "ai_provider_unavailable":
    case "ai_provider_misconfigured":
      return aiFailed("aiUnavailable", { waitSeconds: failure.retryAfterSeconds });
    case "database_unavailable":
    case "service_busy":
      return plan("busy", "reload", { waitSeconds: failure.retryAfterSeconds, backendTrouble: true, outcomeUnknown: true, allowanceMayHaveChanged: ai });
    default:
      break;
  }
  switch (failure.kind) {
    case "timeout":
    case "network":
      // The browser stopped waiting. That does not cancel the server: the draft may have been stored, and an AI
      // attempt may have been counted. Read the incident back instead of sending again.
      return plan("draftOutcomeUnknown", "reload", { outcomeUnknown: true, allowanceMayHaveChanged: ai, backendTrouble: failure.kind === "network" });
    case "not_found":
      return plan(null, "incident_gone");
    case "rate_limited":
      return plan("aiRateLimited", "stay", { waitSeconds: failure.retryAfterSeconds, offerTemplate: ai });
    case "provider":
      return ai ? aiFailed("aiUnavailable") : plan("unexpected", "reload");
    case "unavailable":
      return plan(ai ? "aiUnavailable" : "unavailable", "reload", {
        waitSeconds: failure.retryAfterSeconds,
        offerTemplate: ai,
        allowanceMayHaveChanged: ai,
        backendTrouble: !ai,
        outcomeUnknown: !ai,
      });
    case "conflict":
      return plan("notAllowed", "reload");
    case "validation":
      return plan(ai ? "consentMissing" : "validation", "stay");
    default:
      return plan("unexpected", "reload");
  }
}

/** A failed PATCH mark_reviewed, report_external_submission or close. Never sent again automatically. */
export function planLifecycleError(failure: Failure): ResolveErrorPlan {
  if (failure.kind === "aborted") return plan(null, "none");
  switch (failure.error.code) {
    case "incident_not_found":
      return plan(null, "incident_gone");
    case "incident_closed":
      return plan("closed", "reload");
    case "invalid_transition":
      return plan("notAllowed", "reload");
    case "validation_error":
      return plan("validation", "stay");
    case "database_unavailable":
    case "service_busy":
      return plan("busy", "reload", { waitSeconds: failure.retryAfterSeconds, backendTrouble: true, outcomeUnknown: true });
    default:
      break;
  }
  switch (failure.kind) {
    case "timeout":
    case "network":
    case "unavailable":
      return plan("updateOutcomeUnknown", "reload", { outcomeUnknown: true, backendTrouble: failure.kind !== "timeout", waitSeconds: failure.retryAfterSeconds });
    case "not_found":
      return plan(null, "incident_gone");
    case "conflict":
      return plan("notAllowed", "reload");
    case "rate_limited":
      return plan("busy", "stay", { waitSeconds: failure.retryAfterSeconds });
    default:
      return plan("unexpected", "reload");
  }
}

// ---- clipboard --------------------------------------------------------------------------------------------------

export interface ClipboardWriter {
  writeText(text: string): Promise<void>;
}
/**
 * Writes exactly `text` (the server's `copy_text`) on the customer's request. "failed" covers a missing clipboard,
 * a refused permission and any other error: the interface then offers manual selection. Nothing is logged.
 */
export async function copyExactText(text: string, clipboard: ClipboardWriter | null | undefined): Promise<"copied" | "failed"> {
  if (!clipboard || typeof clipboard.writeText !== "function") return "failed";
  try {
    await clipboard.writeText(text);
    return "copied";
  } catch {
    return "failed";
  }
}

// ---- interface state ---------------------------------------------------------------------------------------------

/** The RESOLVE change in progress. Only one at a time. */
export type ResolveAction = "draft_template" | "draft_ai" | "review" | "report" | "close";
/** A failed RESOLVE change, after the incident was (where needed) read back: `checked` says the GET succeeded. */
export interface ResolveFailure {
  message: ResolveErrorMessage;
  offerTemplate: boolean;
  checked: boolean;
}

// ---- incident page sections ------------------------------------------------------------------------------------

/** The three sections of the incident page. Switching only changes what is visible: nothing is sent or reloaded. */
export const INCIDENT_TABS = ["overview", "protection", "complaint"] as const;
export type IncidentTab = (typeof INCIDENT_TABS)[number];

/** Arrow keys move between tabs (wrapping), Home and End jump to the first and last. Other keys: null. */
export function tabAfterKey(current: IncidentTab, key: string): IncidentTab | null {
  const index = INCIDENT_TABS.indexOf(current);
  const last = INCIDENT_TABS.length - 1;
  switch (key) {
    case "ArrowRight":
      return INCIDENT_TABS[index === last ? 0 : index + 1];
    case "ArrowLeft":
      return INCIDENT_TABS[index === 0 ? last : index - 1];
    case "Home":
      return INCIDENT_TABS[0];
    case "End":
      return INCIDENT_TABS[last];
    default:
      return null;
  }
}
