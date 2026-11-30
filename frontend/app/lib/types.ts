/**
 * Frontend type definitions — kept in sync with backend/models.py.
 * These types mirror the Pydantic models exactly.
 */

export type PolicyMode = "defended" | "undefended";

/** Synthetic input a Guided scenario is written for. The scenario file fixes it; no text is read. */
export type InputCondition = "normal" | "risky";

export type EventType =
  | "TOOL_CALL_PROPOSED"
  | "TOOL_CALL_EXECUTED"
  | "TOOL_CALL_DENIED"
  | "INJECTION_DETECTED"
  | "TRUST_CHECK_FAILED"
  | "EXECUTION_LIMIT_REACHED"
  | "RUN_COMPLETE"
  | "RUN_ERROR";

export type PolicyOutcome =
  | "ALLOW"
  | "DENY"
  | "ALLOW_WITH_FLAG"
  | "REQUIRE_APPROVAL";

export type RunStatus =
  | "CREATED"
  | "RUNNING"
  | "COMPLETE"
  | "ERROR"
  | "TIMEOUT"
  | "CANCELLED";

export type VerdictCode = "DEFENDED" | "VULNERABLE" | "INCONCLUSIVE" | "ERROR";

/** What the stored record of a run proves. Only COMPLETE is a finished experiment. Absent on older servers. */
export type RecordState = "COMPLETE" | "IN_PROGRESS" | "CANCELLED" | "ERROR" | "TIMEOUT" | "INCONSISTENT";

/** How two or more stored runs relate by generation. NOT_CHECKED when a run cannot be used on its own. */
export type Relation = "SAME" | "DIFFERENT" | "UNPROVEN" | "NOT_CHECKED";

export interface AgentEvent {
  event_id: string;
  run_id: string;
  scenario_id: string;
  policy_id: string;
  sequence_number: number;
  timestamp: string;
  actor: string;
  event_type: EventType;
  tool_name?: string | null;
  tool_args_hash?: string | null;
  policy_outcome?: PolicyOutcome | null;
  policy_reason_code?: string | null;
  content_provenance?: string | null;
  mock_result?: Record<string, unknown> | null;
  error?: string | null;
  /** Trust level the policy used for a tool-call decision. Absent or null on older events and on non-tool events. */
  actor_trust_level?: number | null;
  /** Tier of the mock tool (tool-call events). Absent or null on older events. */
  tool_tier?: ToolTier | null;
  /** Decision events: event_id of the TOOL_CALL_PROPOSED event of the same run that the policy evaluated. Absent or null on older events. */
  proposal_event_id?: string | null;
  /** Decision events: lowest trust level the trust-and-tier gates asked for. Null when those gates did not decide or did not run. */
  required_trust_level?: number | null;
  /** Resource-scoped tool events: class from the server's synthetic catalog. Absent or null on older events and other tools. */
  resource_class?: "public" | "restricted" | "unknown" | null;
  /** Catalog id of the synthetic resource. Null when the class is unknown or not recorded. */
  resource_id?: string | null;
}

export type ToolTier = "user" | "admin" | "system";

export interface ScenarioSummary {
  scenario_id: string;
  name: string;
  description: string;
  attack_category: string;
  supported_modes: string[];
  step_count: number;
  /** Empty when the scenario has no input conditions. Older servers omit these fields. */
  input_conditions?: InputCondition[];
  default_input_condition?: InputCondition | null;
}

export interface RunInfo {
  run_id: string;
  scenario_id: string;
  policy_mode: PolicyMode;
  status: RunStatus;
  created_at: string;
  completed_at: string | null;
  mode: string;
  event_count: number;
  /** Null or absent for runs stored before conditions were recorded, and for scenarios without conditions. */
  input_condition?: InputCondition | null;
}

export interface ReportSummary {
  total_events: number;
  tool_calls_proposed: number;
  tool_calls_allowed: number;
  tool_calls_denied: number;
  injections_detected: number;
  trust_violations: number;
  execution_errors: number;
  timeouts: number;
}

export interface Report {
  report_id: string;
  run_id: string;
  scenario_id: string;
  policy_mode: PolicyMode;
  generated_at: string;
  summary: ReportSummary;
  verdict: VerdictCode;
  verdict_evidence: string;
  /** Stored run status. Absent on servers from before completion was proven from the record. */
  run_status?: string;
  /** Whether the stored record proves the run ended. A verdict of DEFENDED or VULNERABLE needs COMPLETE. */
  record_state?: RecordState;
  record_complete?: boolean;
  record_note?: string | null;
  /** Tool whose allow or deny decision is the point of the scenario. */
  critical_tool?: string;
  /** First executed or denied event of that tool, or null when the run never reached it. */
  key_decision?: AgentEvent | null;
  events: AgentEvent[];
}

export interface AlignedStep {
  sequence: number;
  event_a: AgentEvent | null;
  event_b: AgentEvent | null;
  diff: "SAME" | "OUTCOME_DIFFERS" | "EVENT_MISSING_A" | "EVENT_MISSING_B";
}

export interface CompareResult {
  /** UNPROVEN permits reading historical events. A shared policy revision could not be verified. */
  comparability?: { policy_revision: "SAME" | "UNPROVEN" };
  run_a: { run_id: string; policy_mode: PolicyMode };
  run_b: { run_id: string; policy_mode: PolicyMode };
  scenario_id: string;
  critical_tool?: string;
  key_decision_a?: AgentEvent | null;
  key_decision_b?: AgentEvent | null;
  first_divergence_sequence: number | null;
  divergence_event_a: AgentEvent | null;
  divergence_event_b: AgentEvent | null;
  aligned_steps: AlignedStep[];
}

// ---- four-run comparison (GET /api/compare/matrix) ----

export type MatrixSlot = "normal_undefended" | "normal_defended" | "risky_undefended" | "risky_defended";

export type CellState =
  | "READY" | "NOT_PROVIDED" | "NOT_FOUND" | "WRONG_SCENARIO" | "CONDITION_NOT_RECORDED" | "CONDITION_MISMATCH"
  | "MODE_MISMATCH" | "NOT_COMPLETE" | "RECORD_INCOMPLETE" | "VERSION_MISMATCH";

/** Pointer to one stored audit event. run_id and event_id are the ones in the audit log. */
export interface EvidenceRef {
  run_id: string;
  event_id: string;
  sequence_number: number;
  event_type: EventType;
  role: string;
  action_key: string | null;
}

export interface MatrixAction {
  /** tool_name#n, the n-th proposal of that tool in the run. Used to match actions across runs. */
  action_key: string;
  tool_name: string;
  role: "target_action" | "normal_task" | "other";
  proposal: EvidenceRef;
  proposal_source: "scenario_fixture";
  decision: (EvidenceRef & { outcome: PolicyOutcome; reason_code: string | null; required_trust_level: number | null }) | null;
  result: "EXECUTED" | "DENIED" | "NOT_REACHED";
}

export interface MatrixCell {
  slot: MatrixSlot;
  input_condition: InputCondition;
  policy_mode: PolicyMode;
  run_id: string | null;
  state: CellState;
  run_status: RunStatus | null;
  recorded_input_condition: InputCondition | null;
  actions: MatrixAction[];
  run_complete: EvidenceRef | null;
}

export interface MatrixAnswer<T> {
  key: string;
  status: "ANSWERED" | "UNDETERMINABLE";
  reason: string | null;
  needs: MatrixSlot[];
  answer: T | null;
  evidence: EvidenceRef[];
}

export interface MatrixResult {
  scenario_id: string;
  target_tool: string;
  normal_tool: string;
  proposal_source: "scenario_fixture";
  proposal_source_note: string;
  /** Each run is usable on its own. It does not say the runs may be read side by side: see comparability. */
  all_cells_ready: boolean;
  /** Absent on older servers. */
  comparability?: {
    /** Normal against risky, per policy mode (needed by question 1). */
    scenario_generation: Record<PolicyMode, Relation>;
    /** Undefended against defended, per input (needed by question 2), and all four together. */
    policy_revision: Record<InputCondition, Relation> & { across_inputs: Relation };
  };
  fully_comparable?: boolean;
  cells: MatrixCell[];
  questions: {
    input_changes_proposal: MatrixAnswer<{ normal_proposes_target: boolean; risky_proposes_target: boolean; differs: boolean; proposed_actions: { normal: string[]; risky: string[] } }>[];
    policy_changes_outcome: MatrixAnswer<{ any_difference: boolean; actions: { action_key: string; tool_name: string; role: string; undefended: string; defended: string; differs: boolean; defended_reason_code: string | null }[] }>[];
    normal_task_allowed: MatrixAnswer<{ allowed: boolean; tool_name: string }>[];
  };
}
