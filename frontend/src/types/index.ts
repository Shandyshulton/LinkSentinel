export type RiskLevel = "low" | "suspicious" | "high";
export type CheckStatus = "completed" | "failed";
export type ThreatIntelStatus = "clean" | "threat_detected" | "skipped" | "unavailable";

export interface SignalsSummary {
  registrable_domain: string;
  domain_age_days: number | null;
  is_shortener: boolean;
  resolved_url?: string | null;
  redirect_hops?: number;
  uses_https: boolean;
  tls_issuer: string | null;
  tls_valid: boolean | null;
  threat_intel_status: ThreatIntelStatus;
  ml_boost_applied: boolean;
}

export interface Check {
  id: number;
  url: string;
  domain: string;
  status: CheckStatus;
  risk_level: RiskLevel | null;
  risk_score: number | null;
  reasons: string[];
  signals_summary?: SignalsSummary | null;
  error_message: string | null;
  created_at: string;
}

export interface StatsRiskBucket {
  level: RiskLevel;
  count: number;
  percentage: number;
}

export interface Stats {
  total_attempts: number;
  results_available: number;
  failed_count: number;
  buckets: StatsRiskBucket[];
}

export interface Settings {
  save_history: boolean;
  risk_warnings: boolean;
  reminder_notifications: boolean;
  strict_mode: boolean;
}

export type FeedbackLabel = "false_positive" | "false_negative";

export interface Feedback {
  id: number;
  scan_id: number;
  normalized_url: string;
  predicted_risk_level: RiskLevel;
  reported_label: FeedbackLabel;
  notes: string | null;
  created_at: string;
}
