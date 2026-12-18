import type { Language, Money } from "./types";

export type AnomalyConcernLevel = "NONE" | "MEDIUM" | "HIGH";
export type AnomalyStatus = "evaluated" | "insufficient_history";
export type AnomalyMethod =
  | "isolation_forest_and_baseline"
  | "statistical_baseline"
  | "insufficient_history";

export interface PersonaHistoryItem {
  transaction_id: string;
  occurred_at: string;
  amount: Money;
  currency: string;
  category: string;
  merchant_id: string | null;
  recipient_label: string;
}

export interface PersonaSummary {
  profile_id: string;
  display_name: string;
  display_name_hi: string;
  typical_behaviour: string;
  typical_behaviour_hi: string;
  transaction_count: number;
  categories: string[];
  history_preview: PersonaHistoryItem[];
}

export interface ProfileDirectoryResponse {
  directory_version: string;
  synthetic: true;
  notice: string;
  profiles: PersonaSummary[];
}

export interface PaymentAnomalyRequest {
  profile_id: string;
  amount: Money;
  currency: string;
  merchant_id?: string | null;
  category?: string | null;
  hour?: number | null;
  language?: Language;
}

export interface DeviationIndicatorView {
  code: string;
  severity: "info" | "medium" | "high";
  label: string;
  detail: string;
}

export interface AnomalyBaselineView {
  scope: "category_and_recipient" | "category" | "recipient" | "overall" | "none";
  sample_count: number;
  min_amount: Money | null;
  max_amount: Money | null;
  median_amount: Money | null;
  mad_amount: Money | null;
  ratio_to_median: string | null;
}

export interface PaymentAnomalyResponse {
  profile_id: string;
  profile_name: string;
  proposed_amount: Money;
  currency: string;
  category: string | null;
  merchant_id: string | null;
  status: AnomalyStatus;
  concern_level: AnomalyConcernLevel;
  method: AnomalyMethod;
  isolation_forest_used: boolean;
  baseline: AnomalyBaselineView;
  indicators: DeviationIndicatorView[];
  features_evaluated: string[];
  headline: string;
  body: string;
  guidance: string;
  language: Language;
  meta: {
    synthetic_history: true;
    ai_used: false;
    payment_executed: false;
    verification_performed: false;
    request_id: string;
  };
}
