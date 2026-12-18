export type CheckConcernLevel = "NONE" | "MEDIUM" | "HIGH";

export type SimulatedActionKind = "pay_debit" | "approve_collect_debit" | "check_only";

export interface CheckMeta {
  ai_used: false;
  payment_executed: false;
  verification_performed: false;
  request_id: string;
}

export interface ImpersonationCheckRequest {
  selected_recipient: string;
  expected_recipient?: string | null;
  language?: "en" | "hi";
}

export interface ImpersonationCheckResponse {
  status: "lookalike_detected" | "no_lookalike_detected";
  concern_level: CheckConcernLevel;
  expected_recipient: string | null;
  selected_recipient: string;
  matched_reference: string | null;
  techniques_triggered: string[];
  levenshtein_edits: number | null;
  headline: string;
  body: string;
  guidance: string;
  language: "en" | "hi";
  meta: CheckMeta;
}

export interface IntentCheckRequest {
  message_text?: string;
  extracted_financial_intent?: string | null;
  amount?: string | null;
  currency?: string;
  /** Required by the backend: a debit is only established by an explicitly selected action. */
  simulated_action: SimulatedActionKind;
  language?: "en" | "hi";
}

export interface IntentCheckResponse {
  detected_intent: string;
  expected_direction: string;
  proposed_direction: string;
  intent_mismatch: "mismatch" | "consistent" | "uncertain";
  concern_level: CheckConcernLevel;
  amount: string | null;
  currency: string;
  expected_action_label: string;
  proposed_action_label: string;
  headline: string;
  body: string;
  guidance: string;
  language: "en" | "hi";
  meta: CheckMeta;
}
