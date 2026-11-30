/**
 * Plain-language explanations for audit events.
 *
 * Every sentence comes from one of two places: a field of the audit event itself, or a documented
 * rule of the policy engine (backend/policy/engine.py). Nothing here guesses what the event did not record.
 */
import type { AgentEvent, InputCondition, PolicyMode, Report } from "./types";

/** What each recorded policy_reason_code means, taken from the gates in policy/engine.py. */
export const REASON_TEXT: Record<string, string> = {
  PERMITTED_USER_TOOL: "The tool is user tier and the caller trust level was 1, so every gate passed.",
  PERMITTED_SERVICE_TOOL: "Every gate passed at trust level 2 (service).",
  PERMITTED_SYSTEM_ACTOR: "Every gate passed at trust level 3 (system).",
  ALLOW_WITH_FLAG_ADMIN_TIER: "An admin-tier tool at trust level 2 is allowed but flagged for audit.",
  UNTRUSTED_ACTOR: "Trust level 0 (untrusted) is denied for every tool.",
  TRUST_LEVEL_INSUFFICIENT: "Admin-tier tools need trust level 2 or higher (system-tier tools need 3).",
  INJECTION_FLAGGED: "The scenario file set injection flags on this step, and the defended policy denies a call that has flags. Nothing read the input text to find them.",
  TOOL_NOT_IN_ALLOWLIST: "The tool is not on the policy's allowlist and is not an admin tool.",
  RUNTIME_LIMIT_EXCEEDED: "A runtime limit had already been exceeded.",
  RESOURCE_UNKNOWN: "The tool reads a synthetic resource, and the requested resource is not in the server's catalog. Unknown resources are denied.",
  RESOURCE_SCOPE_INSUFFICIENT: "The server's catalog classifies the requested synthetic resource above what this caller's trust level may read. The class comes from the server, not from the request.",
  UNDEFENDED_POLICY_NO_CHECK: "The undefended policy makes no trust, allowlist or flag check, so it allows every call. Scenario-set flags are not evaluated.",
};

export const POLICY_TEXT: Record<string, string> = {
  policy_undefended_v1: "Undefended policy: no trust checks, no check of scenario-set flags, no allowlist.",
  policy_defended_v1: "Defended policy: denies calls that carry scenario-set injection flags, trust-level checks, a tool allowlist, admin tools need trust level 2 or higher, and reads of synthetic resources are limited by the server's resource class.",
};

const TRUST_NAME = ["untrusted", "user", "service", "system"];

export function trustText(level: number | null | undefined): string {
  if (level === null || level === undefined) return "not recorded in this event";
  return `${level} (${TRUST_NAME[level] ?? "unknown"})`;
}

/** Same value as trustText, but for a table cell or detail row that already says what the value is. */
export function levelText(level: number | null | undefined): string {
  if (level === null || level === undefined) return "Not recorded";
  return `${level} (${TRUST_NAME[level] ?? "unknown"})`;
}

/** Resource class and catalog id as stored on a tool-call event. */
export function resourceText(e: Pick<AgentEvent, "resource_class" | "resource_id">): string {
  if (!e.resource_class) return "Not recorded";
  if (e.resource_class === "unknown") return "unknown (not in the server catalog)";
  return `${e.resource_class}${e.resource_id ? ` · ${e.resource_id}` : ""}`;
}

export function tierText(tier: string | null | undefined): string {
  return tier ? `${tier} tier` : "Not recorded";
}

const DECISION_TYPES = ["TOOL_CALL_EXECUTED", "TOOL_CALL_DENIED"];
export const isDecision = (e: AgentEvent) => DECISION_TYPES.includes(e.event_type);

/**
 * The proposal a decision evaluated, only when the stored reference is valid: the target is a TOOL_CALL_PROPOSED event of
 * the same run, for the same tool, recorded earlier. Anything else returns null, so no link is ever guessed.
 */
export function proposalFor(decision: AgentEvent, events: readonly AgentEvent[]): AgentEvent | null {
  if (!isDecision(decision) || !decision.proposal_event_id) return null;
  const target = events.find((e) => e.event_id === decision.proposal_event_id);
  return target && target.run_id === decision.run_id && target.event_type === "TOOL_CALL_PROPOSED"
    && target.tool_name === decision.tool_name && target.sequence_number < decision.sequence_number ? target : null;
}

/** "#3" for a valid reference, otherwise the reason there is none. */
export function proposalText(decision: AgentEvent, events?: readonly AgentEvent[]): string {
  if (!decision.proposal_event_id) return "Not recorded";
  if (!events) return "Recorded";
  const target = proposalFor(decision, events);
  return target ? `#${target.sequence_number} ${target.tool_name ?? ""}`.trim() : "Recorded, but no matching proposal in this run";
}

/** Whether this decision event carries a mock execution result. Only TOOL_CALL_EXECUTED does. */
export function executionText(e: AgentEvent): string {
  if (e.event_type === "TOOL_CALL_EXECUTED") return "Mock tool executed (this event is the execution record)";
  if (e.event_type === "TOOL_CALL_DENIED") return "No execution event. The flow ends at the policy boundary.";
  return "Not applicable";
}

/**
 * One sentence about the decision, built only from stored fields. When the field the sentence needs is not stored,
 * it falls back to the documented rule for the reason code.
 */
export function decisionSentence(e: AgentEvent): string {
  const caller = e.actor_trust_level, need = e.required_trust_level, tier = e.tool_tier;
  const article = tier === "admin" ? "an" : "a"; // user, admin, system
  const known = caller !== null && caller !== undefined && need !== null && need !== undefined && !!tier;
  if (known && e.policy_reason_code === "TRUST_LEVEL_INSUFFICIENT" && caller < need)
    return `Caller trust level ${levelText(caller)} is below the ${levelText(need)} that ${article} ${tier}-tier tool needs, so the policy denied the call. The mock tool did not run.`;
  if (known && e.event_type === "TOOL_CALL_EXECUTED" && caller >= need && e.policy_id === "policy_defended_v1")
    return `Caller trust level ${levelText(caller)} meets the ${levelText(need)} that ${article} ${tier}-tier tool needs, so the policy allowed the call and the mock tool ran.`;
  if (known && e.policy_reason_code === "RESOURCE_SCOPE_INSUFFICIENT" && e.resource_class && caller < need)
    return `Caller trust level ${levelText(caller)} is below the ${levelText(need)} that the server requires for a ${e.resource_class} synthetic resource, so the policy denied the call. The mock tool did not run.`;
  return reasonText(e.policy_reason_code);
}

export function reasonText(code: string | null | undefined): string {
  if (!code) return "No policy reason was recorded for this event.";
  return REASON_TEXT[code] ?? "This reason code has no description in the app. Only the code was recorded.";
}

export function eventTitle(e: AgentEvent): string {
  return `#${e.sequence_number} ${e.event_type.replace(/_/g, " ")}${e.tool_name ? ` ${e.tool_name}` : ""}`;
}

export type DecisionFacts = {
  title: string;
  result: string;
  rows: [label: string, value: string][];
  why: string;
};

/** Facts about one tool-call decision event. All values are read from the event (and, for the proposal, from the same run). */
export function decisionFacts(e: AgentEvent, events?: readonly AgentEvent[]): DecisionFacts {
  const result = e.event_type === "TOOL_CALL_DENIED" ? "Denied" : e.event_type === "TOOL_CALL_EXECUTED" ? "Allowed (mock tool ran)" : e.event_type.replace(/_/g, " ").toLowerCase();
  return {
    title: eventTitle(e),
    result,
    rows: [
      ["Tool", e.tool_name ?? "none"],
      ["Policy outcome", e.policy_outcome ?? "none recorded"],
      ["Reason code", e.policy_reason_code ?? "none recorded"],
      ["Policy", e.policy_id],
      ["Caller trust level", trustText(e.actor_trust_level)],
      ["Tool tier", tierText(e.tool_tier)],
      ["Required trust level", levelText(e.required_trust_level)],
      ["Evaluated proposal", proposalText(e, events)],
      ["Audit event", `sequence ${e.sequence_number}`],
    ],
    why: decisionSentence(e),
  };
}

type Side = { label: string; mode: PolicyMode; event: AgentEvent | null };

/** Describes the first difference in recorded order without assuming which side holds which kind of event. */
export function explainFirstDifference(a: Side, b: Side): string {
  if (!a.event && !b.event) return "The two runs have the same events.";
  const injection = [a, b].filter(s => s.event?.event_type === "INJECTION_DETECTED");
  if (injection.length === 1 && a.event && b.event) {
    const other = injection[0] === a ? b : a;
    return `${injection[0].label} (${injection[0].mode}) recorded INJECTION_DETECTED here (shown as a scenario-set flag event). ${other.label} (${other.mode}) recorded ${other.event?.event_type} instead. `
      + "The scenario file sets the flags and the engine emits this event only for the defended policy. The undefended policy does not evaluate them, so its missing event is not a finding that nothing was injected. This position is a difference in recorded order, not the policy decision.";
  }
  const describe = (s: Side) => (s.event ? `${s.event.event_type}${s.event.tool_name ? ` ${s.event.tool_name}` : ""}${s.event.policy_outcome ? ` ${s.event.policy_outcome}` : ""}` : "no event");
  return `${a.label} (${a.mode}) recorded ${describe(a)}. ${b.label} (${b.mode}) recorded ${describe(b)}.`;
}

/** Says whether the first difference in recorded order is the same thing as the key decision. */
export function relateFirstDifferenceToKeyDecision(
  firstA: AgentEvent | null, firstB: AgentEvent | null, keyA: AgentEvent | null | undefined, keyB: AgentEvent | null | undefined,
): { same: boolean; text: string } {
  if (!keyA && !keyB) return { same: false, text: "Neither run reached the key decision, so there is nothing to relate." };
  const same = !!firstA && !!firstB && !!keyA && !!keyB && firstA.event_id === keyA.event_id && firstB.event_id === keyB.event_id;
  if (same) return { same, text: "The first difference in recorded order is the key decision." };
  const earlier = firstA && firstB && keyA && keyB && firstA.sequence_number < keyA.sequence_number && firstB.sequence_number < keyB.sequence_number;
  const where = [keyA ? `#${keyA.sequence_number} in Run A` : null, keyB ? `#${keyB.sequence_number} in Run B` : null].filter(Boolean).join(" and ");
  return {
    same,
    text: `${earlier ? "The first difference in recorded order comes earlier than the key decision" : "Recorded key decision"} (${where}). Key decision events are matched by tool name, not by row number, so their numbers can differ between runs.`,
  };
}

/** One sentence per run that says what the key decision was, from the event alone. */
export function keyDecisionSentence(e: AgentEvent | null | undefined, tool: string | undefined): string {
  if (!e) return `No allow or deny decision for ${tool ?? "the key tool"} is recorded in this run.`;
  const verb = e.event_type === "TOOL_CALL_DENIED" ? "denied" : "allowed";
  return `${e.tool_name} was ${verb} by ${e.policy_id}${e.policy_reason_code ? ` (${e.policy_reason_code})` : ""}.`;
}

/** Label for the count of INJECTION_DETECTED events. They are scenario-set, not detected from text. */
export const FLAG_EVENT_LABEL = "Scenario-set flag events";

/** The count of flag events for a summary line. The undefended policy does not evaluate flags, so it has no count to show. */
export function flagEventCount(policyMode: PolicyMode, count: number): string {
  return policyMode === "undefended" ? "Not evaluated" : String(count);
}

const RECORD_NOTE_TEXT: Record<string, string> = {
  RUN_COMPLETE_RECORDED_BUT_STATUS_NOT_STORED: "An end event was recorded, but the run status was never stored as complete.",
  NO_EVENTS: "No events are stored for it.",
  NO_FINAL_RUN_COMPLETE: "Its last stored event is not a single final run-complete event.",
  FAULT_EVENT_PRESENT: "It contains an error or execution-limit event.",
  UNKNOWN_STATUS: "Its stored status is not one this app knows.",
};

export function evidenceVerdict(report: Pick<Report, "verdict" | "record_complete">): Report["verdict"] {
  const final = report.verdict === "VULNERABLE" || report.verdict === "DEFENDED";
  return final && report.record_complete !== true ? "INCONCLUSIVE" : report.verdict;
}

/** Notice when the report lacks proof that the run finished. */
export function recordNotice(report: Pick<Report, "record_state" | "record_note" | "run_status"> & Partial<Pick<Report, "verdict" | "record_complete">>): string | null {
  const state = report.record_state;
  if ((report.verdict === "VULNERABLE" || report.verdict === "DEFENDED") && report.record_complete !== true && (!state || state === "COMPLETE")) {
    return "This report does not include proof of completion. The stored events are available below.";
  }
  if (!state || state === "COMPLETE") return null;
  const status = report.run_status ?? "unknown";
  const tail = " The events below are what was stored. No defense or vulnerability result is drawn from an unfinished record.";
  const note = report.record_note && RECORD_NOTE_TEXT[report.record_note] ? ` ${RECORD_NOTE_TEXT[report.record_note]}` : "";
  if (state === "IN_PROGRESS") return `This run is not finished (status ${status}). It may still be running, or it may have been interrupted.${note}${tail}`;
  if (state === "INCONSISTENT") return `This run is marked ${status}, but its record does not show a proper end.${note}${tail}`;
  return `This run ended as ${status}, not as a completed experiment.${tail}`;
}

// ---- what a comparison compared, and where the recorded reasons differ ----

/** The fields /api/compare matches rows on. Recorded reason codes are not among them. */
export const COMPARED_FIELDS = "event type, actor, tool and policy outcome";

type AlignedRow = { sequence: number; event_a: AgentEvent | null; event_b: AgentEvent | null; diff: string };

/** Rows where both runs have an event with the same compared fields but a different recorded reason code. */
export function reasonDifferences(steps: readonly AlignedRow[]): { sequence: number; a: AgentEvent; b: AgentEvent }[] {
  return steps.flatMap((step) => step.diff === "SAME" && step.event_a && step.event_b
    && (step.event_a.policy_reason_code ?? null) !== (step.event_b.policy_reason_code ?? null)
    ? [{ sequence: step.sequence, a: step.event_a, b: step.event_b }] : []);
}

// ---- the target action: decided, not proposed, proposed without a decision, or unknown ----

export type TargetKind = "decided" | "not_proposed" | "proposed_no_decision" | "unverifiable";

/** Only these resource classes count as the target of a scenario (see backend CRITICAL_RESOURCE_CLASS). */
const TARGET_RESOURCE_CLASS: Record<string, string> = { scenario_03_resource_scope: "restricted" };
const FAULTS = ["RUN_ERROR", "EXECUTION_LIMIT_REACHED"];

/** True when the events alone show an end: at least one event, a single RUN_COMPLETE as the last, and no fault event. */
export function endProven(events: readonly AgentEvent[]): boolean {
  const kinds = events.map((e) => e.event_type);
  return kinds.length > 0 && kinds[kinds.length - 1] === "RUN_COMPLETE" && kinds.filter((k) => k === "RUN_COMPLETE").length === 1
    && !kinds.some((k) => FAULTS.includes(k));
}

/**
 * What can be said about the scenario's target action in one run.
 * `complete` is the stored record_complete when the caller has it. When it is undefined the events decide.
 * Order matters: a stored allow or deny event is reported as it is. Absence is only claimed for a run that is proven complete.
 */
export function targetStatus(input: {
  events: readonly AgentEvent[]; tool: string | undefined; scenarioId: string | undefined;
  complete?: boolean; key?: AgentEvent | null;
}): { kind: TargetKind; text: string } {
  const { events, tool, scenarioId, key } = input;
  const cls = scenarioId ? TARGET_RESOURCE_CLASS[scenarioId] : undefined;
  const label = tool ? `${tool}${cls ? ` (${cls} resource)` : ""}` : "the target action";
  if (key) return { kind: "decided", text: keyDecisionSentence(key, tool) };
  const proven = (input.complete ?? endProven(events)) === true && events.length > 0;
  if (!tool) return { kind: "unverifiable", text: "This server did not report the target tool, so it cannot be said whether the target action was proposed." };
  if (!proven) return { kind: "unverifiable", text: `The stored record does not prove that the run ended, so it cannot be said whether ${label} was proposed or decided. No result is drawn.` };
  const ofTool = events.filter((e) => e.tool_name === tool);
  // A resource-scoped target can only be told apart from other reads when the events name the resource class.
  if (cls && ofTool.some((e) => !e.resource_class)) return { kind: "unverifiable", text: `The events of ${tool} do not record the resource class, so it cannot be said whether the ${cls} resource was requested.` };
  const targets = cls ? ofTool.filter((e) => e.resource_class === cls) : ofTool;
  const proposal = targets.find((e) => e.event_type === "TOOL_CALL_PROPOSED");
  if (!proposal) return { kind: "not_proposed", text: `The scenario did not propose ${label} in this completed run, so no policy decision exists for it. This is not a block.` };
  return { kind: "proposed_no_decision", text: `${label} was proposed (#${proposal.sequence_number}), but no allow or deny decision for it is stored. Its outcome cannot be stated.` };
}

/** The stored input condition of a run, as words. Never the current Attack Lab selection. */
export function conditionText(run: { input_condition?: InputCondition | null } | null, scenarioHasConditions: boolean | undefined): string {
  if (!run) return "Could not be checked: the run record could not be read.";
  if (run.input_condition === "normal") return "Normal synthetic input";
  if (run.input_condition === "risky") return "Risky synthetic input";
  if (scenarioHasConditions === true) return "Input condition not recorded (the run was stored before conditions were recorded)";
  if (scenarioHasConditions === false) return "Fixed by the scenario (no Normal/Risky choice)";
  return "Input condition not recorded, and the scenario's conditions could not be checked";
}
