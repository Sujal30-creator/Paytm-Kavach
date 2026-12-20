import type {
  AmountSource,
  AssessmentResponse,
  Candidate,
  Comparison,
  Language,
  Outcome,
  PaymentSignal,
  RecipientStatus,
  RecipientSummary,
  RelatedAmount,
  Severity,
} from "./types";

/**
 * Turns a payment assessment into what the result screen shows. Presentation only.
 *
 * The backend decides everything that matters: the outcome, the expected amount and its source, the difference and
 * its direction, whether it is significant, the recipient status and every signal's severity. This module never
 * computes an amount, never changes a severity and never derives a different outcome. It only chooses which of the
 * backend's own facts to put first, and which label to show for each code.
 */

/** The single most important thing to show first. Chosen from the backend's signals, never from arithmetic. */
export type ResultFocus =
  | "combined"
  | "overpayment"
  | "recipient_conflict"
  | "underpayment"
  | "amount_difference"
  | "recipient_incomplete"
  | "completed_payment"
  | "correction"
  | "currency"
  | "confirmation"
  | "no_mismatch"
  | "insufficient"
  | "other";

export type Tone = "critical" | "warning" | "info" | "neutral";

/** The colour family follows the backend outcome only. */
export const OUTCOME_TONE: Record<Outcome, Tone> = {
  strong_warning: "critical",
  review_required: "warning",
  confirmation_required: "info",
  no_detected_mismatch: "neutral",
  insufficient_information: "neutral",
};

export const SIGNAL_CODES = [
  "amount_mismatch",
  "significant_overpayment",
  "significant_underpayment",
  "significant_customer_correction",
  "recipient_mismatch",
  "recipient_unknown",
  "recipient_not_comparable",
  "amount_confirmation_required",
  "ambiguous_requested_amount",
  "completed_payment_context",
  "insufficient_payment_context",
  "currency_mismatch",
  "urgency_present",
] as const;
export type SignalCode = (typeof SIGNAL_CODES)[number];

export const RECIPIENT_REASONS = [
  "directory_identifier_match",
  "name_only_match",
  "identifier_conflict",
  "name_conflict",
  "proposed_unlisted",
  "expected_unlisted",
  "unlisted_identifier_match",
  "expected_missing",
  "expected_masked",
  "expected_ambiguous",
  "proposed_missing",
  "proposed_masked",
  "proposed_ambiguous",
] as const;
export type RecipientReason = (typeof RECIPIENT_REASONS)[number] | "not_evaluated";

export const RELATED_REASONS = [
  "proposed_matches_total_due",
  "proposed_matches_already_paid",
  "proposed_matches_minimum_due",
  "proposed_matches_late_fee",
  "proposed_matches_discount",
  "proposed_matches_reference",
  "proposed_matches_other_requested",
  "proposed_matches_multiple_amounts",
] as const;
export type RelatedReason = (typeof RELATED_REASONS)[number];

export const CONFIRMATION_REASONS = [
  "image_amount",
  "competing_requested_amounts",
  "words_only_amount",
  "amount_not_grounded",
  "no_requested_amount",
] as const;
export type ConfirmationReason = (typeof CONFIRMATION_REASONS)[number];

export const LIMITATION_CODES = [
  "recipient_not_verified",
  "directory_is_synthetic",
  "thresholds_not_validated",
  "amount_read_from_image",
  "customer_corrected_amount",
  "paid_amount_not_verified",
  "expected_currency_unstated",
] as const;
export type LimitationCode = (typeof LIMITATION_CODES)[number];

export const ACTION_CODES = [
  "review_amount",
  "review_recipient",
  "confirm_amount",
  "check_official_source",
  "cancel_payment",
] as const;
export type ActionCode = (typeof ACTION_CODES)[number];

export interface ReasonItem {
  code: SignalCode | "other";
  /** The backend severity, unchanged. */
  severity: Severity;
  /** The backend's reason code for this signal (for example "identifier_conflict"). */
  reason: string;
  details: Record<string, string | string[]>;
}

export interface Baseline {
  amount: string;
  currency: string | null;
  source: AmountSource;
  /** Only for a customer correction: what was read before the customer corrected it. */
  originalAmount: string | null;
}

export interface RecipientPanel {
  status: RecipientStatus;
  reason: RecipientReason;
  expected: RecipientSummary | null;
  proposed: RecipientSummary | null;
  /** The severity of the backend's recipient signal, or null when there is none (an identifier match). */
  severity: Severity | null;
}

export interface NoteItem<C extends string> {
  code: C | "other";
  /** The backend's localised text, when it is in the language on screen. Otherwise the UI shows its own label. */
  backendText: string | null;
}

export interface AssessmentView {
  outcome: Outcome;
  tone: Tone;
  focus: ResultFocus;
  /** The comparison exactly as returned. Null when the backend did not compare amounts. */
  comparison: Comparison | null;
  /** The difference to feature. Null for an exact match and whenever no comparison was made (never zero). */
  difference: { amount: string; direction: "over" | "under" } | null;
  baseline: Baseline | null;
  proposed: { amount: string; currency: string };
  related: RelatedAmount | null;
  recipient: RecipientPanel;
  /** Every signal, strongest first, in backend order within a severity. */
  reasons: ReasonItem[];
  /** Review or strong signals the headline and the two comparison panels do not already explain. */
  otherReasons: ReasonItem[];
  confirmation: {
    required: boolean;
    reason: ConfirmationReason | null;
    candidates: Candidate[];
  };
  correction: { original: string; corrected: string; direction: string } | null;
  limitations: NoteItem<LimitationCode>[];
  actions: NoteItem<ActionCode>[];
  /** True when the backend's own headline and body are in the language on screen. */
  backendTextMatches: boolean;
  /** "Use the requested amount" is offered only when there is a settled baseline that differs from the entry. */
  canUseBaseline: boolean;
}

const SEVERITY_RANK: Record<Severity, number> = { strong: 0, review: 1, info: 2 };

function isKnown<T extends string>(list: readonly T[], value: string): value is T {
  return (list as readonly string[]).includes(value);
}

function signalCode(code: string): SignalCode | "other" {
  return isKnown(SIGNAL_CODES, code) ? code : "other";
}

function find(signals: PaymentSignal[], code: SignalCode, severity?: Severity): PaymentSignal | undefined {
  return signals.find((signal) => signal.code === code && (severity === undefined || signal.severity === severity));
}

/** Codes the headline or the comparison panels already explain, per focus. */
const COVERED: Record<ResultFocus, SignalCode[]> = {
  combined: ["significant_overpayment", "amount_mismatch", "recipient_mismatch"],
  overpayment: ["significant_overpayment", "amount_mismatch"],
  recipient_conflict: ["recipient_mismatch"],
  underpayment: ["significant_underpayment", "amount_mismatch"],
  amount_difference: ["amount_mismatch"],
  recipient_incomplete: [],
  completed_payment: ["completed_payment_context"],
  correction: ["significant_customer_correction"],
  currency: ["currency_mismatch"],
  confirmation: ["amount_confirmation_required", "ambiguous_requested_amount"],
  no_mismatch: [],
  insufficient: ["insufficient_payment_context"],
  other: [],
};

/** Recipient signals are always explained by the recipient panel, whatever the focus. */
const RECIPIENT_SIGNALS: SignalCode[] = ["recipient_mismatch", "recipient_unknown", "recipient_not_comparable"];
/** The amount panel shows the difference itself, so amount_mismatch never needs its own line. */
const AMOUNT_PANEL_SIGNALS: SignalCode[] = ["amount_mismatch"];

export function chooseFocus(assessment: AssessmentResponse): ResultFocus {
  const { outcome, signals, amounts } = assessment;
  const strongOver = find(signals, "significant_overpayment", "strong");
  const strongRecipient = find(signals, "recipient_mismatch", "strong");
  if (outcome === "confirmation_required") return "confirmation";
  if (outcome === "insufficient_information") return "insufficient";
  if (strongOver && strongRecipient) return "combined";
  if (strongOver) return "overpayment";
  if (strongRecipient) return "recipient_conflict";
  if (find(signals, "completed_payment_context")) return "completed_payment";
  if (find(signals, "currency_mismatch")) return "currency";
  if (find(signals, "significant_underpayment")) return "underpayment";
  if (find(signals, "significant_customer_correction")) return "correction";
  if (find(signals, "amount_mismatch") && amounts.comparison && !amounts.comparison.exact_match) {
    return "amount_difference";
  }
  if (find(signals, "recipient_mismatch")) return "recipient_conflict";
  if (
    amounts.comparison?.exact_match &&
    signals.some(
      (signal) =>
        (signal.code === "recipient_unknown" || signal.code === "recipient_not_comparable") &&
        signal.severity !== "info",
    )
  ) {
    return "recipient_incomplete";
  }
  if (outcome === "no_detected_mismatch") return "no_mismatch";
  return "other";
}

export function buildAssessmentView(assessment: AssessmentResponse, language: Language): AssessmentView {
  const { outcome, amounts, recipient, signals, confirmation, warning } = assessment;
  const focus = chooseFocus(assessment);
  const comparison = amounts.comparison;
  const reasons: ReasonItem[] = signals
    .map((signal, index) => ({ signal, index }))
    .sort((a, b) => SEVERITY_RANK[a.signal.severity] - SEVERITY_RANK[b.signal.severity] || a.index - b.index)
    .map(({ signal }) => ({
      code: signalCode(signal.code),
      severity: signal.severity,
      reason: signal.reason,
      details: signal.details ?? {},
    }));
  const covered = new Set<string>([...COVERED[focus], ...RECIPIENT_SIGNALS, ...AMOUNT_PANEL_SIGNALS]);
  const otherReasons = reasons.filter((item) => item.severity !== "info" && !covered.has(item.code));
  const recipientSignal = signals.find((signal) => RECIPIENT_SIGNALS.includes(signal.code as SignalCode));
  const confirmationSignal =
    find(signals, "ambiguous_requested_amount") ?? find(signals, "amount_confirmation_required");
  const correctionSignal = find(signals, "significant_customer_correction");
  const expected = amounts.expected;
  const backendTextMatches = warning.language === language;
  const noteText = (list: { code: string; text: string }[], code: string) =>
    backendTextMatches ? (list.find((note) => note.code === code)?.text ?? null) : null;
  return {
    outcome,
    tone: OUTCOME_TONE[outcome] ?? "neutral",
    focus,
    comparison,
    difference:
      comparison && !comparison.exact_match && comparison.direction !== "equal"
        ? { amount: comparison.difference, direction: comparison.direction }
        : null,
    baseline: expected
      ? {
          amount: expected.amount,
          currency: expected.currency,
          source: expected.source,
          originalAmount: expected.source === "customer_corrected" ? expected.original_extracted_amount : null,
        }
      : null,
    proposed: { amount: amounts.proposed.amount, currency: amounts.proposed.currency },
    related: comparison?.related_amount ?? null,
    recipient: {
      status: recipient.status,
      reason: isKnown(RECIPIENT_REASONS, recipient.reason) ? recipient.reason : "not_evaluated",
      expected: recipient.expected,
      proposed: recipient.proposed,
      severity: recipientSignal?.severity ?? null,
    },
    reasons,
    otherReasons,
    confirmation: {
      required: confirmation.state === "required",
      reason:
        confirmationSignal && isKnown(CONFIRMATION_REASONS, confirmationSignal.reason)
          ? confirmationSignal.reason
          : null,
      candidates: confirmation.state === "required" ? confirmation.candidates : [],
    },
    correction: correctionSignal
      ? {
          original: String(correctionSignal.details.original_extracted_amount ?? ""),
          corrected: String(correctionSignal.details.corrected_amount ?? ""),
          direction: String(correctionSignal.details.direction ?? ""),
        }
      : null,
    limitations: assessment.limitations.map((code) => ({
      code: isKnown(LIMITATION_CODES, code) ? code : "other",
      backendText: noteText(warning.limitation_notes, code),
    })),
    actions: assessment.recommended_actions.map((code) => ({
      code: isKnown(ACTION_CODES, code) ? code : "other",
      backendText: noteText(warning.action_labels, code),
    })),
    backendTextMatches,
    canUseBaseline:
      expected !== null &&
      comparison !== null &&
      !comparison.exact_match &&
      outcome !== "confirmation_required" &&
      outcome !== "insufficient_information",
  };
}

/** A previous assessment may predate the language switch. */
export function spokenSummary(
  assessment: AssessmentResponse,
  language: Language,
  localizedSummary: string,
): { text: string; language: Language } {
  const warning = assessment.warning;
  return {
    text: warning.language === language
      ? [warning.headline, warning.body].join(". ")
      : localizedSummary,
    language,
  };
}
