// Mirrors the backend Pydantic contracts (app/models). Kept intentionally loose
// where the backend uses open dicts (evidence, content).

export type TraceStatus = "PASS" | "FAIL" | "HALT" | "DEGRADED" | "WARN" | "INFO";

export interface TraceEvent {
  stage: string;
  check_name: string;
  status: TraceStatus;
  detail: string;
  evidence: Record<string, unknown>;
  confidence_delta: number;
  latency_ms: number | null;
  sequence: number;
}

export interface FinancialStep {
  label: string;
  amount: number;
  note?: string | null;
}

export interface FinancialBreakdown {
  claimed_amount: number;
  covered_amount: number;
  network_discount_percent: number;
  network_discount_amount: number;
  amount_after_discount: number;
  copay_percent: number;
  copay_amount: number;
  amount_after_copay: number;
  approved_amount: number;
  is_network_hospital: boolean;
  steps: FinancialStep[];
}

export interface LineItemDecision {
  description: string;
  amount: number;
  covered: boolean;
  reason: string;
}

export interface ClaimDecision {
  decision: "APPROVED" | "PARTIAL" | "REJECTED" | "MANUAL_REVIEW";
  approved_amount: number;
  claimed_amount: number;
  confidence_score: number;
  reasons: string[];
  rejection_reasons: string[];
  line_item_decisions: LineItemDecision[];
  financial_breakdown: FinancialBreakdown | null;
  degraded: boolean;
  manual_review_recommended: boolean;
  notes: string[];
}

export interface PipelineResult {
  claim_id: string;
  member_id: string;
  outcome_type: "DECISION" | "DOCUMENT_ISSUE";
  document_issue_message: string | null;
  decision: ClaimDecision | null;
  fraud: { fraud_score: number; signals: { name: string; triggered: boolean; detail: string }[] } | null;
  degraded: boolean;
  degraded_stages: string[];
  trace: TraceEvent[];
}

export interface ClaimSummary {
  claim_id: string;
  member_id: string;
  claim_category: string;
  treatment_date: string;
  claimed_amount: number;
  outcome_type: string;
  decision: string | null;
  approved_amount: number;
  confidence_score: number | null;
  degraded: boolean;
}

export interface Member {
  member_id: string;
  name: string;
  relationship?: string | null;
}

export interface TestCase {
  case_id: string;
  case_name: string;
  description: string;
  input: Record<string, unknown>;
  expected: Record<string, unknown>;
}
