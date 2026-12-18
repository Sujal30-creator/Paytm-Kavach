import { formatIndianGrouping } from "./money.ts";
import type { AnalysisResponse, ExtractedAmount, Grounding, ScamAnalysis, SemanticPatternMatch } from "./types";
/**
 * Turns an analysis response into what the "Here's what Kavach understood" screen shows. This is presentation logic
 * only. It never computes, sums, ranks or picks an amount: the requested amount is exactly `result.requested_amount`
 * (or nothing), each listed amount keeps the role the backend gave it, and no value is invented.
 */
/** What kind of message the backend says this is. */
export type RequestKind =
  | "payment_request"
  | "completed_payment"
  | "not_payment"
  | "sensitive_request"
  | "no_clear_request"
  | "insufficient";
/** How far the requested amount can be trusted, using the backend's own grounding fields. */
export type AmountSituation =
  /** The amount was found in the message text. */
  | "grounded"
  /** Read from a screenshot. The backend cannot check it against text. */
  | "image_unconfirmed"
  /** Written in words, so it could not be matched to digits in the text. */
  | "words_only"
  /** The backend named an amount but could not match it to the message text. */
  | "not_grounded"
  /** Several competing amounts and no single requested amount. */
  | "ambiguous"
  /** No requested amount was found. */
  | "none";
export const KNOWN_ROLES = [
  "requested",
  "total_due",
  "already_paid",
  "minimum_due",
  "late_fee",
  "discount",
  "reference",
  "unclear",
  "other",
] as const;
export type AmountRoleKey = (typeof KNOWN_ROLES)[number];
export type GroundingKey = Grounding | "unknown";
export interface BreakdownRow {
  role: AmountRoleKey;
  /** A "requested" amount among competing amounts is only a possibility until the customer chooses. */
  possibleOnly: boolean;
  amount: string;
  currency: string | null;
  currencyUnclear: boolean;
  grounding: GroundingKey;
  evidenceText: string | null;
}
export type EvidenceState = "found" | "not_found" | "unchecked";
export interface EvidenceRow {
  text: string;
  state: EvidenceState;
}
export interface AnalysisView {
  kind: RequestKind;
  amountSituation: AmountSituation;
  requestedAmount: { amount: string; currency: string | null; currencyUnclear: boolean } | null;
  needsConfirmation: boolean;
  breakdown: BreakdownRow[];
  showBreakdown: boolean;
  evidence: EvidenceRow[];
  amountEvidence: BreakdownRow[];
  claimedRecipient: { name: string | null; handle: string | null } | null;
  claimedOrganisation: string | null;
  purpose: string | null;
  deadlines: string[];
  urgency: string[];
  observedFacts: string[];
  inferredConcerns: string[];
  missingInformation: string[];
  ambiguityIndicators: string[];
  nextSteps: string[];
  explanation: string;
  scamAnalysis: ScamAnalysis | null;
  semanticPatterns: SemanticPatternMatch[];
  /** Whether the journey may go on to the payment step, and how strongly to suggest it. */
  canContinue: boolean;
  continueEmphasis: "primary" | "secondary";
  transparency: {
    demonstration: boolean;
    externalProcessing: boolean;
    durable: boolean;
    provider: string;
    retentionHours: number | null;
    inputType: "text" | "image";
  };
}
const SENSITIVE_INTENTS = new Set(["credential_or_otp_request", "account_verification_request", "refund_or_reward_offer"]);
function roleKey(role: string): AmountRoleKey {
  return (KNOWN_ROLES as readonly string[]).includes(role) ? (role as AmountRoleKey) : "other";
}
function groundingKey(value: string | null | undefined): GroundingKey {
  return value === "grounded" || value === "not_grounded" || value === "not_checkable" ? value : "unknown";
}
/** A currency other than INR (or none) is shown as the amount plus a note, never relabelled as rupees. */
function currencyIsUnclear(currency: string | null): boolean {
  return currency !== null && currency !== "INR";
}
function toRow(item: ExtractedAmount, ambiguous: boolean): BreakdownRow {
  const role = roleKey(item.role);
  return {
    role,
    possibleOnly: ambiguous && role === "requested",
    amount: item.amount,
    currency: item.currency,
    currencyUnclear: currencyIsUnclear(item.currency),
    grounding: groundingKey(item.grounding),
    evidenceText: item.evidence_text?.trim() ? item.evidence_text : null,
  };
}
function classify(analysis: AnalysisResponse, hasAlreadyPaid: boolean): RequestKind {
  const { result, status } = analysis;
  if (status === "insufficient_input") return "insufficient";
  if (SENSITIVE_INTENTS.has(result.financial_intent)) return "sensitive_request";
  if (result.financial_intent === "not_financial") return "not_payment";
  if (result.financial_intent === "informational") {
    return hasAlreadyPaid && !result.requested_amount ? "completed_payment" : "not_payment";
  }
  if (result.financial_intent === "cannot_determine") return "no_clear_request";
  return "payment_request";
}
function situationOf(analysis: AnalysisResponse): AmountSituation {
  const { result, input_type: inputType } = analysis;
  if (result.amount_ambiguity) return "ambiguous";
  if (!result.requested_amount) return "none";
  if (result.requested_amount_grounding === "grounded") return "grounded";
  if (result.requested_amount_grounding === "not_checkable") {
    return inputType === "image" ? "image_unconfirmed" : "words_only";
  }
  return "not_grounded";
}
export function retentionHours(createdAt: string, expiresAt: string): number | null {
  const start = Date.parse(createdAt);
  const end = Date.parse(expiresAt);
  if (Number.isNaN(start) || Number.isNaN(end) || end <= start) return null;
  return Math.round((end - start) / 3_600_000);
}
export function buildAnalysisView(analysis: AnalysisResponse): AnalysisView {
  const { result, meta } = analysis;
  const ambiguous = result.amount_ambiguity;
  const breakdown = result.amounts.map((item) => toRow(item, ambiguous));
  const kind = classify(
    analysis,
    breakdown.some((row) => row.role === "already_paid"),
  );
  const amountSituation = situationOf(analysis);
  // With competing amounts there is no single requested amount to present, even if a field were present.
  const requested = result.requested_amount && !ambiguous ? result.requested_amount : null;
  const requestedAmount = requested
    ? { amount: requested.amount, currency: requested.currency, currencyUnclear: currencyIsUnclear(requested.currency) }
    : null;
  // One listed amount that is just the requested amount again adds nothing. Anything else is worth listing.
  const onlyRepeatsRequested =
    breakdown.length === 1 &&
    breakdown[0].role === "requested" &&
    requestedAmount !== null &&
    breakdown[0].amount === requestedAmount.amount;
  // Competing amounts are already listed in the amount summary. Listing them again here would only repeat them.
  const onlyPossibleAmounts = breakdown.length > 0 && breakdown.every((row) => row.possibleOnly);
  const showBreakdown = breakdown.length > 0 && !onlyRepeatsRequested && !onlyPossibleAmounts;
  const needsConfirmation = ["image_unconfirmed", "words_only", "not_grounded", "ambiguous"].includes(amountSituation);
  const canContinue = kind !== "insufficient";
  const strongPath = kind === "payment_request" && amountSituation !== "none";
  return {
    kind,
    amountSituation,
    requestedAmount,
    needsConfirmation,
    breakdown,
    showBreakdown,
    evidence: result.evidence.map((item) => ({
      text: item.text,
      state: item.found_in_input === true ? "found" : item.found_in_input === false ? "not_found" : "unchecked",
    })),
    amountEvidence: breakdown.filter((row) => row.evidenceText !== null),
    claimedRecipient:
      result.claimed_recipient && (result.claimed_recipient.name || result.claimed_recipient.handle)
        ? { name: result.claimed_recipient.name || null, handle: result.claimed_recipient.handle || null }
        : null,
    claimedOrganisation: result.claimed_organisation || null,
    purpose: result.payment_purpose || null,
    deadlines: result.deadlines,
    urgency: result.urgency_indicators,
    observedFacts: result.observed_facts,
    inferredConcerns: result.inferred_concerns,
    missingInformation: result.missing_information,
    ambiguityIndicators: result.ambiguity_indicators,
    nextSteps: result.suggested_next_steps,
    explanation: result.explanation,
    scamAnalysis: result.scam_analysis ?? null,
    semanticPatterns: result.semantic_patterns ?? [],
    canContinue,
    continueEmphasis: strongPath ? "primary" : "secondary",
    transparency: {
      demonstration: meta.execution_mode === "mock",
      externalProcessing: meta.external_ai_processing,
      durable: meta.persistence === "durable",
      provider: meta.provider,
      retentionHours: retentionHours(analysis.created_at, analysis.expires_at),
      inputType: analysis.input_type,
    },
  };
}
/** "₹1,500", or "1,500" with a separate note when the backend did not read the currency as rupees. */
export function moneyText(amount: string, currency: string | null): string {
  const grouped = formatIndianGrouping(amount);
  return currency === "INR" || currency === null ? `₹${grouped}` : grouped;
}
