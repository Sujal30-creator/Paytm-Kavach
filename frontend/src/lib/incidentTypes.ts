import type { Language, Money } from "./types";

/**
 * Phase 3 (protect and resolve) contract. These types follow `backend/app/schemas/incident.py` and
 * `docs/incident-api-integration.md` section 11 exactly. Money is always a decimal string. The server owns every
 * number, status, plan and timeline entry: nothing here is computed by the browser.
 */

export const PAYMENT_STATUSES = ["not_made", "made_by_customer", "made_without_customer_authorisation", "unknown"] as const;
export type PaymentStatus = (typeof PAYMENT_STATUSES)[number];

export const SENSITIVE_SHARING = ["yes", "no", "unsure"] as const;
export type SensitiveSharing = (typeof SENSITIVE_SHARING)[number];

export const SHARED_INFO_TYPES = ["otp", "upi_pin", "card_details", "password", "other"] as const;
export type SharedInfoType = (typeof SHARED_INFO_TYPES)[number];

export const CUSTOMER_PROBLEMS = [
  "unrecognised_transaction",
  "wrong_amount",
  "wrong_recipient",
  "duplicate_payment",
  "impersonation",
  "suspicious_request",
] as const;
export type CustomerProblem = (typeof CUSTOMER_PROBLEMS)[number];

export const PAYMENT_METHODS = ["upi", "card", "net_banking", "wallet", "cash_or_other", "unknown"] as const;
export type PaymentMethod = (typeof PAYMENT_METHODS)[number];

export const INCIDENT_CATEGORIES = [
  "sensitive_information_shared",
  "unauthorised_transaction",
  "incorrect_recipient",
  "duplicate_payment",
  "incorrect_amount",
  "impersonation",
  "suspicious_payment_request",
  "other",
] as const;
export type IncidentCategory = (typeof INCIDENT_CATEGORIES)[number];

export const INCIDENT_STATUSES = [
  "guidance_available",
  "draft_prepared",
  "customer_reviewed",
  "customer_reported_external_submission",
  "closed_by_customer",
] as const;
export type IncidentStatus = (typeof INCIDENT_STATUSES)[number];

export type Provenance = "customer_entered" | "prefilled_from_analysis" | "prefilled_from_assessment" | "proposed_payment";
export const NEEDS_INFO = ["payment_status", "sensitive_info_shared", "reported_amount", "intended_amount", "incident_date", "payment_method"] as const;
export type NeedsInfo = (typeof NEEDS_INFO)[number];
export type ExternalChannel = "bank" | "payment_app" | "cybercrime_portal" | "police" | "rbi_complaint_portal" | "other";
export type TimelineCode =
  | "incident_created"
  | "facts_updated"
  | "draft_generated"
  | "draft_reviewed"
  | "external_submission_reported"
  | "incident_closed";
export type NextStep = "provide_more_information" | "create_incident" | "prepare_complaint_draft";
export type ResourceKind = "helpline_and_portal" | "portal" | "in_app_process" | "directory";
export type LimitationCode =
  | "guidance_is_general"
  | "not_legal_or_financial_advice"
  | "demo_no_complaint_submitted"
  | "some_official_channels_not_verified";

/** What the customer states. Every field is optional on the plan request (the server applies defaults). */
export interface CustomerFacts {
  primary_category?: IncidentCategory | null;
  payment_status?: PaymentStatus;
  sensitive_info_shared?: SensitiveSharing;
  shared_info_types?: SharedInfoType[];
  reported_problems?: CustomerProblem[];
  reported_amount?: Money | null;
  intended_amount?: Money | null;
  currency?: "INR";
  payment_method?: PaymentMethod;
  /** YYYY-MM-DD, the India calendar date. */
  incident_date?: string | null;
  description?: string | null;
  analysis_id?: string | null;
  assessment_id?: string | null;
  language?: Language;
}

export type PlanRequest = CustomerFacts;

export interface CreateIncidentRequest extends CustomerFacts {
  primary_category: IncidentCategory;
  payment_status: PaymentStatus;
  sensitive_info_shared: SensitiveSharing;
  customer_confirmed: true;
}

export type PatchRequest =
  | { action: "update_facts"; customer_confirmed: true; facts: CustomerFacts }
  | { action: "mark_reviewed" }
  | { action: "report_external_submission"; channel: ExternalChannel }
  | { action: "close" };

export interface DraftRequest {
  mode?: "template" | "ai";
  language?: Language;
  /** Must be true when mode is "ai", and only after the customer accepted the consent notice. */
  consent_external_ai?: boolean;
}

export interface ActionView {
  code: string;
  priority: "immediate" | "follow_up";
  basis: "official_guidance" | "general_practice";
  text: string;
  resource_ids: string[];
}

export interface ResourceView {
  id: string;
  organisation: string;
  kind: ResourceKind;
  title: string;
  url: string | null;
  phone: string | null;
  scope: string;
  limitations: string;
  verification: "verified";
  source_url: string;
  last_checked: string;
}

export interface Discrepancy {
  difference: Money;
  direction: "over" | "under" | "equal";
  basis: "customer_reported";
  currency: "INR";
}

export interface Concern {
  category: IncidentCategory;
  basis: "customer_reported" | "rule_inferred_from_customer_facts" | "rule_inferred_from_analysis";
  reason_code: string;
}

export interface PrefilledAmount {
  amount: Money;
  currency: "INR";
  provenance: Provenance;
  source: string | null;
}

export interface ProtectionPlan {
  language: Language;
  classification: {
    primary_category: IncidentCategory;
    primary_source: "customer_selected" | "customer_accepted_suggestion" | "suggested";
    suggested_primary: IncidentCategory;
    other_reason: "insufficient_information" | "no_rule_matched" | null;
    additional_concerns: Concern[];
    concerns: Concern[];
    observations: { code: string; applies_to: "proposed_payment_only" }[];
    complete: boolean;
  };
  situation: { key: string; headline: string; summary: string; note: string | null };
  discrepancy: Discrepancy | null;
  context: {
    analysis_available: boolean;
    assessment_available: boolean;
    financial_intent: string | null;
    message_category: string | null;
    urgency_present: boolean;
    prefilled_intended_amount: PrefilledAmount | null;
    proposed_amount: PrefilledAmount | null;
    assessment_outcome: string | null;
    assessment_signals: string[];
    recipient_signal: string | null;
  };
  actions: ActionView[];
  resources: ResourceView[];
  needs_more_information: NeedsInfo[];
  next_steps: NextStep[];
  limitations: { code: LimitationCode; text: string }[];
  meta: {
    guidance_version: string;
    resources_version: string;
    schema_version: string;
    ai_used: false;
    language: Language;
    translation_note: string | null;
  };
}

export interface DraftView {
  language: Language;
  draft_kind: "payment_complaint" | "request_enquiry" | "incident_summary";
  subject: string;
  summary: string;
  confirmed_details: {
    code: string;
    label: string;
    value: string;
    amount: Money | null;
    currency: "INR" | null;
    provenance: Provenance | null;
    provenance_note: string | null;
  }[];
  discrepancy: {
    intended_amount: Money;
    reported_amount: Money;
    difference: Money;
    direction: "over" | "under";
    currency: "INR";
    basis: "customer_reported";
    direction_text: string;
    text: string;
  } | null;
  requested_assistance: string;
  evidence_checklist: string[];
  missing_information: NeedsInfo[];
  missing_information_text: string[];
  copy_text: string;
  review_notice: string;
  generation_notice: string;
  limitations: { code: string; text: string }[];
  generation: {
    mode: "template" | "ai";
    execution: "template" | "mock" | "live";
    ai_used: boolean;
    provider: string | null;
    model: string | null;
    prompt_version: string | null;
    template_version: string | null;
    consent_external_ai: boolean;
  };
  facts_digest: string;
  generated_at: string;
}

export interface TimelineEvent {
  code: TimelineCode;
  at: string;
  actor: "system" | "customer";
  channel: string | null;
  mode: "ai" | "template" | null;
}

export interface IncidentResponse {
  incident_id: string;
  demo_reference: string;
  status: IncidentStatus;
  revision: number;
  language: Language;
  facts: CustomerFacts;
  intended_amount_provenance: Provenance | null;
  plan: ProtectionPlan;
  draft_state: "none" | "current" | "stale";
  draft: DraftView | null;
  stale_draft_notice: string | null;
  ai_drafts: { used: number; limit: number; remaining: number };
  external_submission: {
    channel: string;
    reported_at: string;
    reported_by: "customer";
    verified: false;
    note: string;
  } | null;
  timeline: TimelineEvent[];
  source: { source_state: "not_linked" | "available" | "removed_early"; source_available: boolean; source_expires_at: string | null };
  warnings: string[];
  created_at: string;
  updated_at: string;
  expires_at: string;
  meta: {
    request_id: string;
    persistence: "ephemeral" | "durable";
    schema_version: string;
    demo_only: true;
    notice: string;
    complaint_submitted: false;
    payment_executed: false;
  };
}
