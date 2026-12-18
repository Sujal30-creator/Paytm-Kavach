export type Language = "en" | "hi";

export type Outcome =
  | "no_detected_mismatch"
  | "review_required"
  | "strong_warning"
  | "confirmation_required"
  | "insufficient_information";

export type Severity = "info" | "review" | "strong";

export type AmountSource =
  | "ai_extracted"
  | "grounded_text"
  | "customer_confirmed"
  | "customer_corrected";

export type ConfirmationState =
  | "not_needed"
  | "required"
  | "not_applicable"
  | "customer_confirmed"
  | "customer_corrected";

export type RecipientStatus =
  | "identifier_match"
  | "name_only_match"
  | "mismatch"
  | "unknown"
  | "not_comparable";

export type RecommendedAction =
  | "review_amount"
  | "review_recipient"
  | "confirm_amount"
  | "check_official_source"
  | "cancel_payment";

export type Grounding = "grounded" | "not_checkable" | "not_grounded";

export type SignalStrength = "low" | "medium" | "high";
export type ScamConcernLevel = "NONE" | "MEDIUM" | "HIGH";

export interface ManipulationSignal {
  kind: "manipulation" | "scam_category";
  label: string;
  strength: SignalStrength;
  matched_evidence: string[];
}

export interface ScamAnalysis {
  concern_level: ScamConcernLevel;
  signals: ManipulationSignal[];
  recommended_action: string | null;
}

export interface SemanticPatternMatch {
  pattern_id: string;
  pattern_title: string;
  pattern_title_hi: string;
  category: string;
  match_strength: SignalStrength;
  common_characteristics: string[];
  common_characteristics_hi: string[];
  matched_cues: string[];
  guidance: string;
  guidance_hi: string;
}

export interface SemanticMatchResponse {
  scam_analysis: ScamAnalysis | null;
  semantic_patterns: SemanticPatternMatch[];
  meta: {
    ai_used: false;
    verification_performed: false;
    request_id: string;
  };
}

/** Money is always a decimal string such as "4999.00". Never a number. */
export type Money = string;

export interface MoneyValue {
  amount: Money;
  currency: string | null;
}

export interface ExtractedAmount {
  amount: Money;
  currency: string | null;
  role: string;
  evidence_text?: string | null;
  grounding: Grounding;
}

export interface ClaimedRecipient {
  name: string | null;
  handle: string | null;
}

export interface EvidenceQuote {
  text: string;
  found_in_input: boolean | null;
}

export interface AnalysisResult {
  detected_language: string;
  financial_intent: string;
  message_category: string;
  claimed_organisation: string | null;
  claimed_recipient: ClaimedRecipient | null;
  payment_purpose: string | null;
  requested_amount: MoneyValue | null;
  requested_amount_grounding: Grounding | null;
  amount_ambiguity: boolean;
  amounts: ExtractedAmount[];
  deadlines: string[];
  urgency_indicators: string[];
  evidence: EvidenceQuote[];
  observed_facts: string[];
  inferred_concerns: string[];
  missing_information: string[];
  ambiguity_indicators: string[];
  explanation: string;
  suggested_next_steps: string[];
  scam_analysis?: ScamAnalysis | null;
  semantic_patterns?: SemanticPatternMatch[];
}

export interface AnalysisMeta {
  provider: string;
  execution_mode: string;
  model: string | null;
  prompt_version: string;
  schema_version: string;
  external_ai_processing: boolean;
  persistence: string;
  verification_performed: boolean;
  request_id: string;
}

export interface AnalysisResponse {
  analysis_id: string;
  input_type: "text" | "image";
  status: "completed" | "insufficient_input";
  created_at: string;
  expires_at: string;
  result: AnalysisResult;
  meta: AnalysisMeta;
}

export interface DemoMerchant {
  merchant_id: string;
  display_name: string;
  category: string;
  synthetic_payment_handle: string;
}

export interface MerchantDirectory {
  directory_version: string;
  synthetic: true;
  notice: string;
  merchants: DemoMerchant[];
}

/** At most one of the three fields. */
export interface PaymentRecipient {
  merchant_id?: string;
  handle?: string;
  display_name?: string;
}

export interface ProposedPayment {
  amount: Money;
  currency: "INR";
  recipient?: PaymentRecipient | null;
}

export type ConfirmationRequest =
  | { action: "confirm"; candidate_id: string }
  | { action: "correct"; amount: Money; currency: "INR" };

export interface AssessmentRequest {
  analysis_id: string;
  proposed_payment: ProposedPayment;
  confirmation_id?: string;
  language?: Language;
}

export interface ExpectedAmount {
  amount: Money;
  currency: string | null;
  source: AmountSource;
  original_extracted_amount: Money | null;
}

export interface ConfirmationResponse {
  confirmation_id: string;
  analysis_id: string;
  state: "customer_confirmed" | "customer_corrected";
  revision: number;
  candidate_id: string | null;
  expected_amount: ExpectedAmount;
  differs_from_extracted: boolean;
  created_at: string;
  expires_at: string;
  notice: string;
  meta: {
    request_id: string;
    payment_executed: false;
    verification_performed: false;
  };
}

export interface Candidate {
  candidate_id: string;
  amount: Money;
  currency: string | null;
  role: string;
  source: AmountSource;
}

export interface RelatedAmount {
  reason: string;
  roles: string[];
  amount: Money;
  currency: string | null;
  uncertain: boolean;
  paid_amount: Money | null;
}

export interface Comparison {
  difference: Money;
  direction: "over" | "under" | "equal";
  relative_percent: string | null;
  exact_match: boolean;
  significant: boolean;
  related_amount: RelatedAmount | null;
}

export interface RecipientSummary {
  kind: "merchant" | "unlisted" | "masked" | "ambiguous";
  merchant_id: string | null;
  display_name: string | null;
}

export interface PaymentSignal {
  code: string;
  severity: Severity;
  reason: string;
  details: Record<string, string | string[]>;
}

export interface LocalisedNote {
  code: string;
  text: string;
}

export interface PaymentWarning {
  headline: string;
  body: string;
  language: Language;
  template_version: string;
  limitation_notes: LocalisedNote[];
  action_labels: LocalisedNote[];
}

export interface AssessmentResponse {
  assessment_id: string;
  analysis_id: string;
  created_at: string;
  expires_at: string;
  outcome: Outcome;
  analysis: {
    input_type: "text" | "image";
    financial_intent: string;
    message_category: string;
    claimed_organisation: string | null;
    deadlines: string[];
  };
  amounts: {
    expected: ExpectedAmount | null;
    proposed: { amount: Money; currency: string };
    comparison: Comparison | null;
  };
  recipient: {
    status: RecipientStatus;
    reason: string;
    expected: RecipientSummary | null;
    proposed: RecipientSummary | null;
  };
  confirmation: {
    state: ConfirmationState;
    confirmation_id: string | null;
    revision: number | null;
    candidates: Candidate[];
  };
  signals: PaymentSignal[];
  warning: PaymentWarning;
  recommended_actions: RecommendedAction[];
  limitations: string[];
  meta: {
    directory_version: string;
    directory_synthetic: true;
    thresholds: { significant_percent: string; significant_min_amount: string };
    schema_version: string;
    ai_used: false;
    payment_executed: false;
    verification_performed: false;
    request_id: string;
  };
}

export interface ApiErrorField {
  location: string;
  reason: string;
}

export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    details: { fields?: ApiErrorField[]; reason?: string; limit?: number } | null;
    request_id: string;
  };
}

export type DependencyStatus = "operational" | "configured" | "unavailable" | "disabled";

export interface ReadinessModes {
  ai_provider: "mock" | "gemini";
  ai_execution_mode: "mock" | "live";
  persistence: "memory" | "postgres";
}

/** GET /api/v1/health/ready. A 503 answer uses this body too (it is not the error envelope). */
export interface ReadinessResponse {
  status: "ready" | "not_ready";
  version: string;
  modes: ReadinessModes;
  dependencies: Record<string, DependencyStatus>;
}
