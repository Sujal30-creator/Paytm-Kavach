import type { AssessmentView, Tone } from "./assessmentView";
import type { PaymentAnomalyResponse } from "./anomalyTypes";
import type { ImpersonationCheckResponse, IntentCheckResponse } from "./protectionCheckTypes";
import type { Money, ScamAnalysis, SemanticPatternMatch } from "./types";

/**
 * One coherent result screen from the authoritative payment assessment and the optional local checks.
 * Presentation only.
 *
 * - The backend assessment is never changed: its outcome, amounts, difference, recipient status and severities are
 *   passed through. Nothing here computes or rounds money; every amount is a string copied from a response.
 * - The optional checks (message wording, personalised anomaly, lookalike recipient, payment direction) are
 *   advisory. They can raise attention above a deterministic "no mismatch" or "could not compare", but they can
 *   never lower or hide a deterministic warning, and they are never presented as confirmed fraud.
 * - There is no aggregate score or percentage. Order comes from fixed, documented rules.
 */

export type CheckStatus = "pending" | "completed" | "unavailable" | "insufficient_information" | "not_applicable";

export interface CheckResult<T> {
  status: CheckStatus;
  data: T | null;
}

export type CheckKey = "message" | "anomaly" | "impersonation" | "intent";

export interface MessageChecks {
  scam: ScamAnalysis | null;
  patterns: SemanticPatternMatch[];
}

export interface UnifiedInput {
  view: AssessmentView;
  message: CheckResult<MessageChecks>;
  anomaly: CheckResult<PaymentAnomalyResponse>;
  impersonation: CheckResult<ImpersonationCheckResponse>;
  intent: CheckResult<IntentCheckResponse>;
}

/** "high": a credible, specific concern from a completed check. "review": worth a look, weaker evidence. */
export type FindingLevel = "high" | "review";

export type Finding =
  | {
      kind: "direction_conflict";
      level: FindingLevel;
      /** Copied from the intent response (already localised there). */
      expectedLabel: string;
      proposedLabel: string;
      detectedIntent: string;
      amount: Money | null;
    }
  | {
      kind: "lookalike_recipient";
      level: FindingLevel;
      expected: string | null;
      selected: string;
      matchedReference: string | null;
      edits: number | null;
    }
  | {
      kind: "unusual_amount";
      level: FindingLevel;
      proposed: Money;
      currency: string;
      median: Money | null;
      min: Money | null;
      max: Money | null;
      ratio: string | null;
      sampleCount: number;
      scope: PaymentAnomalyResponse["baseline"]["scope"];
      profileName: string;
    }
  | {
      kind: "message_pressure";
      level: FindingLevel;
      /** Technique codes with the cues copied from the message, strongest first. */
      techniques: { label: string; evidence: string[] }[];
      categories: string[];
      /** The resembled pattern, shown once even when the classifier and the pattern library agree. */
      pattern: { title: string; titleHi: string; cues: string[] } | null;
      recommendedAction: string | null;
    };

export type FindingKind = Finding["kind"];

/** What leads the result screen. */
export type PrimaryKind = "deterministic" | "direction_conflict" | "advisory";

export interface UnifiedView {
  primary: PrimaryKind;
  /** The colour family for the head of the result. Never lower than the backend outcome's own tone. */
  tone: Tone;
  /** All distinct findings, most actionable first. Empty when no check raised a concern. */
  findings: Finding[];
  /** The finding that leads when `primary` is not deterministic. */
  lead: Finding | null;
  /** High findings that are not the lead: named in the summary so nothing important is below the fold. */
  alsoInSummary: Finding[];
  /** True when the deterministic "no mismatch" note must not be shown as reassurance. */
  suppressReassurance: boolean;
  /** True when "Finish demonstration" must not be the main button. */
  demoteFinish: boolean;
  /** Checks that were attempted but returned no usable answer. Never reported as completed. */
  unavailable: CheckKey[];
  /** Checks that ran and found nothing to raise (shown as a neutral line, never a success banner). */
  clear: CheckKey[];
  pending: CheckKey[];
  /** Whether the anomaly panel should describe the amount comparison, and how. */
  amountComparison: "not_compared" | "match" | "differ";
  /**
   * Why the deterministic check could not compare amounts, when both responses say so:
   * "direction_not_comparable" only when the direction conflict leads, the backend returned
   * insufficient_information with insufficient_payment_context / no_payment_request, and the intent check reported
   * money expected in (CREDIT) and the selected action sending money out (DEBIT). Otherwise null.
   */
  comparisonContext: "direction_not_comparable" | null;
}

const ORDER: FindingKind[] = ["direction_conflict", "lookalike_recipient", "unusual_amount", "message_pressure"];

/** Scam classifier categories and the pattern-library patterns that describe the same concern. */
export const CATEGORY_PATTERN: Record<string, string> = {
  fake_kyc_update: "fake_kyc_verification",
  electricity_disconnection: "electricity_disconnection_scare",
  fake_refund: "fake_refund_or_reward",
  cashback_and_rewards: "fake_refund_or_reward",
  fake_customer_support: "fake_customer_support",
  government_impersonation: "government_legal_impersonation",
  job_and_task_scam: "job_task_advance_fee",
  investment_manipulation: "investment_high_returns",
  fake_delivery_charges: "fake_parcel_delivery_fee",
  emergency_money_request: "emergency_impersonation_request",
};

const STRENGTH_RANK = { high: 0, medium: 1, low: 2 } as const;

function messageFinding(checks: MessageChecks): Finding | null {
  const scam = checks.scam;
  const scamLevel = scam?.concern_level ?? "NONE";
  const strongPattern = checks.patterns.find((p) => p.match_strength !== "low") ?? null;
  if (scamLevel === "NONE" && !strongPattern) return null;
  const signals = [...(scam?.signals ?? [])].sort(
    (a, b) => STRENGTH_RANK[a.strength] - STRENGTH_RANK[b.strength],
  );
  // Each evidence span is shown once, under the strongest technique it supports.
  const seen = new Set<string>();
  const techniques = signals
    .filter((s) => s.kind === "manipulation")
    .map((s) => ({
      label: s.label,
      evidence: s.matched_evidence.filter((e) => {
        const key = e.toLocaleLowerCase();
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      }),
    }));
  const categories = signals.filter((s) => s.kind === "scam_category").map((s) => s.label);
  // One message finding: a pattern that describes a detected category is the same concern, shown once.
  const pattern = strongPattern
    ? { title: strongPattern.pattern_title, titleHi: strongPattern.pattern_title_hi, cues: strongPattern.matched_cues }
    : null;
  const level: FindingLevel =
    scamLevel === "HIGH" || (strongPattern?.match_strength === "high" && scamLevel !== "NONE") ? "high" : "review";
  return { kind: "message_pressure", level, techniques, categories, pattern, recommendedAction: scam?.recommended_action ?? null };
}

/** Patterns that duplicate a detected classifier category (used by tests and the analysis step). */
export function duplicatePatternIds(checks: MessageChecks): string[] {
  const categories = new Set((checks.scam?.signals ?? []).filter((s) => s.kind === "scam_category").map((s) => s.label));
  const covered = new Set([...categories].map((c) => CATEGORY_PATTERN[c]).filter(Boolean));
  return checks.patterns.filter((p) => covered.has(p.pattern_id)).map((p) => p.pattern_id);
}

function completed<T>(result: CheckResult<T>): T | null {
  return result.status === "completed" ? result.data : null;
}

export function buildUnifiedView(input: UnifiedInput): UnifiedView {
  const { view } = input;
  const findings: Finding[] = [];

  const intent = completed(input.intent);
  if (intent && intent.intent_mismatch === "mismatch" && intent.concern_level !== "NONE") {
    findings.push({
      kind: "direction_conflict",
      level: intent.concern_level === "HIGH" ? "high" : "review",
      expectedLabel: intent.expected_action_label,
      proposedLabel: intent.proposed_action_label,
      detectedIntent: intent.detected_intent,
      amount: intent.amount,
    });
  }

  const lookalike = completed(input.impersonation);
  if (lookalike && lookalike.status === "lookalike_detected" && lookalike.concern_level !== "NONE") {
    findings.push({
      kind: "lookalike_recipient",
      level: lookalike.concern_level === "HIGH" ? "high" : "review",
      expected: lookalike.expected_recipient,
      selected: lookalike.selected_recipient,
      matchedReference: lookalike.matched_reference,
      edits: lookalike.levenshtein_edits,
    });
  }

  const anomaly = completed(input.anomaly);
  if (anomaly && anomaly.status === "evaluated" && anomaly.concern_level !== "NONE") {
    findings.push({
      kind: "unusual_amount",
      level: anomaly.concern_level === "HIGH" ? "high" : "review",
      proposed: anomaly.proposed_amount,
      currency: anomaly.currency,
      median: anomaly.baseline.median_amount,
      min: anomaly.baseline.min_amount,
      max: anomaly.baseline.max_amount,
      ratio: anomaly.baseline.ratio_to_median,
      sampleCount: anomaly.baseline.sample_count,
      scope: anomaly.baseline.scope,
      profileName: anomaly.profile_name,
    });
  }

  const message = completed(input.message);
  const msgFinding = message ? messageFinding(message) : null;
  if (msgFinding) findings.push(msgFinding);

  // Priority: high before review; within a level, direction > lookalike recipient > unusual amount > message.
  findings.sort((a, b) => {
    if (a.level !== b.level) return a.level === "high" ? -1 : 1;
    return ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind);
  });

  const high = findings.filter((f) => f.level === "high");
  const outcome = view.outcome;
  let primary: PrimaryKind = "deterministic";
  let lead: Finding | null = null;
  if (outcome === "strong_warning" || outcome === "confirmation_required") {
    primary = "deterministic"; // an authoritative warning or a required confirmation always leads
  } else if (high.some((f) => f.kind === "direction_conflict")) {
    primary = "direction_conflict";
    lead = high.find((f) => f.kind === "direction_conflict") ?? null;
  } else if (high.length > 0) {
    primary = "advisory";
    lead = high[0];
  }

  const tone: Tone =
    primary === "direction_conflict" ? "critical" : primary === "advisory" ? (view.tone === "critical" ? "critical" : "warning") : view.tone;

  const statuses: [CheckKey, CheckResult<unknown>][] = [
    ["message", input.message],
    ["anomaly", input.anomaly],
    ["impersonation", input.impersonation],
    ["intent", input.intent],
  ];
  const raised = new Set<CheckKey>(
    findings.map((f) =>
      f.kind === "direction_conflict"
        ? "intent"
        : f.kind === "lookalike_recipient"
          ? "impersonation"
          : f.kind === "unusual_amount"
            ? "anomaly"
            : "message",
    ),
  );

  const directionNotComparable =
    primary === "direction_conflict" &&
    outcome === "insufficient_information" &&
    intent !== null &&
    intent.expected_direction === "CREDIT" &&
    intent.proposed_direction === "DEBIT" &&
    view.reasons.some((r) => r.code === "insufficient_payment_context" && r.reason === "no_payment_request");

  return {
    comparisonContext: directionNotComparable ? "direction_not_comparable" : null,
    primary: outcome === "confirmation_required" ? "deterministic" : primary,
    tone,
    findings: outcome === "confirmation_required" ? [] : findings,
    lead,
    alsoInSummary: outcome === "confirmation_required" ? [] : high.filter((f) => f !== lead),
    suppressReassurance: outcome === "no_detected_mismatch" && findings.length > 0,
    demoteFinish: outcome === "no_detected_mismatch" && high.length > 0,
    unavailable: statuses.filter(([, r]) => r.status === "unavailable").map(([k]) => k),
    clear: statuses.filter(([k, r]) => r.status === "completed" && !raised.has(k)).map(([k]) => k),
    pending: statuses.filter(([, r]) => r.status === "pending").map(([k]) => k),
    amountComparison: !view.comparison ? "not_compared" : view.comparison.exact_match ? "match" : "differ",
  };
}

/** The spoken result follows the visible lead, so speech never contradicts the screen. */
export function unifiedSpokenParts(unified: UnifiedView): { leadsWithFinding: boolean; lead: Finding | null } {
  return { leadsWithFinding: unified.primary !== "deterministic", lead: unified.lead };
}
