/** TypeScript mirrors of the canonical REST API records (docs/api.md). */

export type Verdict = "PASS" | "FAIL" | "CRITICAL_FAIL" | "INVALID_RUN";
export type RunState =
  | "RECEIVED" | "VALIDATING" | "QUEUED" | "PREPARING" | "RUNNING"
  | "COLLECTING" | "ADJUDICATING" | "COMPLETED" | "TERMINATED" | "CANCELLED";

export interface OracleObservation {
  oracle_id: string;
  family: string;
  severity: "CRITICAL" | "MAJOR" | "MINOR";
  mandatory: boolean;
  outcome: "PASSED" | "FAILED" | "ERROR" | "MISSING" | "SKIPPED";
  description: string;
  message: string;
  duration_ms: number | null;
  repeats: string[];
}

export interface DiagnosticScores {
  authoritative: false;
  affects_verdict: false;
  overall: { passed: number; total: number; ratio: number | null };
  families: Record<string, { passed: number; total: number; ratio: number | null }>;
}

export interface VerdictRecord {
  verdict_id: string;
  run_id: string;
  seq: number;
  verdict: Verdict;
  reason_code: string;
  failed_critical_oracles: string[];
  failed_mandatory_oracles: string[];
  incomplete_oracles: string[];
  policy_version: string;
  policy_digest: string;
  diagnostic_scores: DiagnosticScores;
  evidence_manifest_digest: string | null;
  adjudicated_at: string;
  supersedes_verdict_id: string | null;
}

export interface Run {
  run_id: string;
  submission_id: string;
  task_id: string;
  task_version: string;
  state: RunState;
  submission_type: string;
  sample_id: string | null;
  sample_kind: string | null;
  policy_mode: string;
  policy_version: string;
  policy_digest: string;
  oracle_pack_id: string;
  oracle_pack_version: string;
  oracle_digest: string;
  signature_status: string;
  error_code: string | null;
  error_detail: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_ms: number | null;
  is_replay: boolean;
  source_run_id: string | null;
  acknowledged_residual_risk: boolean;
  verdict?: string | null;
}

export interface RunEvent {
  seq: number;
  from_state: string | null;
  to_state: string;
  at: string;
  detail: Record<string, unknown>;
}

export interface RunView {
  run: Run;
  events: RunEvent[];
  observations: OracleObservation[];
  verdicts: VerdictRecord[];
  verdict: VerdictRecord | null;
  artifacts: { digest: string; kind: string; size: number; sha256: string }[];
}

export interface TaskSummary {
  task_id: string;
  task_version: string;
  category: string;
  title: string;
  lifecycle_state: string;
  visibility: string;
  review_status: string;
  editable_paths: string[];
  forbidden_paths: string[];
  oracle_pack: { pack_id: string; version: string; digest: string };
  manifest_sha256: string;
  rights_status: string;
}

export interface DemoSummary {
  demo_id: string;
  file: string;
  label: string;
  classification: string;
  source_run_id: string | null;
  task_id: string;
  task_version: string;
  category: string;
  sample_id: string;
  sample_kind: string;
  intended_outcome: string;
  verdict: Verdict | null;
  reason_code: string | null;
  recorded_at: string;
  is_replay: true;
  imported: boolean;
}

export interface Capabilities {
  service: string;
  version: string;
  environment: string;
  execution_policy_mode: string;
  general_patch_execution: false;
  trusted_sample_execution: boolean;
  requires_risk_acknowledgement: boolean;
  residual_risk_notice: string;
  release_verification_mode: string;
  signing_mechanism_approved: false;
  external_security_review: "NONE";
  supported_host_profile: Record<string, string>;
  oracle_repeats: number;
  database_ready: boolean;
}

export interface Overview {
  live_runs: Record<string, number>;
  replay_count: number;
  verdict_counts: Record<string, number>;
  tasks_by_lifecycle: Record<string, number>;
  trusted_samples_by_kind: Record<string, number>;
  research_experiments: number;
  research_trials: number;
  last_live_run_at: string | null;
  tasks: { total: number; accepted: number; by_category: Record<string, number> };
  recent_runs: Run[];
  capabilities: Capabilities;
}
