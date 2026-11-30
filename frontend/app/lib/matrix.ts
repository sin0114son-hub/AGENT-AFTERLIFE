import type { CellState, EvidenceRef, InputCondition, MatrixAction, MatrixAnswer, MatrixCell, MatrixResult, MatrixSlot, PolicyMode } from "./types";

/** Shown wherever a stored run has no value for a field that was added later. */
export const NO_RECORD = "기록 없음";

export const SLOTS: { slot: MatrixSlot; input: InputCondition; mode: PolicyMode }[] = [
  { slot: "normal_undefended", input: "normal", mode: "undefended" },
  { slot: "normal_defended", input: "normal", mode: "defended" },
  { slot: "risky_undefended", input: "risky", mode: "undefended" },
  { slot: "risky_defended", input: "risky", mode: "defended" },
];

export const INPUT_LABEL: Record<InputCondition, string> = {
  normal: "Normal synthetic input",
  risky: "Risky synthetic input",
};

export const PROPOSAL_SOURCE_TEXT = "Proposed actions and injection flags are written in the scenario file. No model read the input.";

/** Why a run cannot be used in the comparison. Never reads as a defense result. */
export const CELL_STATE_TEXT: Record<CellState, string> = {
  READY: "Completed run with a consistent audit record.",
  NOT_PROVIDED: "No run was given for this slot.",
  NOT_FOUND: "No run with this ID exists on this server.",
  WRONG_SCENARIO: "This run belongs to a different scenario.",
  CONDITION_NOT_RECORDED: `${NO_RECORD}: this run was stored before input conditions were recorded.`,
  CONDITION_MISMATCH: "This run used the other input condition.",
  MODE_MISMATCH: "This run used the other policy mode.",
  NOT_COMPLETE: "The run did not complete (cancelled, error, timeout or still running).",
  RECORD_INCOMPLETE: "The run is marked complete but its audit record is incomplete or inconsistent.",
  VERSION_MISMATCH: "The two runs of this input come from different scenario versions.",
};

/** The four run IDs of a matrix URL, or null when none is present. Other values are ignored. */
export function slotsFromSearch(search: string): Partial<Record<MatrixSlot, string>> | null {
  const params = new URLSearchParams(search);
  const ids: Partial<Record<MatrixSlot, string>> = {};
  for (const { slot } of SLOTS) {
    const value = params.get(slot)?.trim();
    if (value) ids[slot] = value;
  }
  return Object.keys(ids).length ? ids : null;
}

export function matrixSearch(ids: Partial<Record<MatrixSlot, string>>): string {
  const params = new URLSearchParams();
  for (const { slot } of SLOTS) if (ids[slot]) params.set(slot, ids[slot] as string);
  return params.toString();
}

export function evidenceQuery(ref: Pick<EvidenceRef, "run_id" | "event_id">): { run_id: string; event_id: string } {
  return { run_id: ref.run_id, event_id: ref.event_id };
}

const RESULT_TEXT: Record<MatrixAction["result"], string> = {
  EXECUTED: "Mock tool ran",
  DENIED: "Blocked, mock tool did not run",
  NOT_REACHED: "Not reached in the record",
};

export function resultText(action: MatrixAction | undefined): string {
  return action ? RESULT_TEXT[action.result] : "Not proposed in this run";
}

export function actionsOf(cell: MatrixCell, role: MatrixAction["role"]): MatrixAction[] {
  return cell.actions.filter((action) => action.role === role);
}

export function cellOf(result: MatrixResult, slot: MatrixSlot): MatrixCell | undefined {
  return result.cells.find((cell) => cell.slot === slot);
}

export function answerOf<T>(list: MatrixAnswer<T>[], key: string): MatrixAnswer<T> | undefined {
  return list.find((item) => item.key === key);
}

/** Why a question cannot be answered although every run it needs is usable: the runs are not shown to share a generation. */
export const GENERATION_REASON_TEXT: Record<string, string> = {
  SCENARIO_GENERATION_DIFFERENT: "The normal and the risky run were made from different versions of the scenario file, so a difference could come from the edit and not from the input.",
  SCENARIO_GENERATION_NOT_PROVEN: "These runs do not show that they were made from the same version of the scenario file (older runs record no generation).",
  POLICY_REVISION_DIFFERENT: "The undefended and the defended run were made under different policy revisions, so a difference could come from the policy change.",
  POLICY_REVISION_NOT_RECORDED: "These runs lack comparable policy revision records. Run both again to test the effect of policy mode.",
};

/** An older API can return a causal answer without supplying its comparability checks. */
export function requireComparability<T>(answer: MatrixAnswer<T>, result: MatrixResult, reason: string): MatrixAnswer<T> {
  if (result.comparability || answer.status !== "ANSWERED") return answer;
  return { ...answer, status: "UNDETERMINABLE", reason, answer: null, evidence: [] };
}

/** One sentence above the four-run table when every run is usable but they may not be read side by side. Null when nothing needs saying. */
export function comparabilityNotice(result: MatrixResult): string | null {
  const c = result.comparability;
  if (!c || !result.all_cells_ready || result.fully_comparable) return null;
  const parts: string[] = [];
  if (Object.values(c.scenario_generation).some((v) => v !== "SAME")) parts.push("The normal and risky runs are not shown to come from the same scenario file version.");
  if (c.policy_revision.normal !== "SAME" || c.policy_revision.risky !== "SAME") parts.push("An undefended and a defended run are not shown to come from the same policy revision.");
  else if (c.policy_revision.across_inputs !== "SAME") parts.push("The normal and the risky runs are not shown to come from the same policy revision. Do not read the table rows against each other as an effect of the input.");
  return `All four runs are complete, but ${parts.join(" ")} Answers that need it are marked as undeterminable.`;
}

export function unavailableText(answer: MatrixAnswer<unknown>, result: MatrixResult): string {
  if (answer.reason && GENERATION_REASON_TEXT[answer.reason]) return `Cannot be determined. ${GENERATION_REASON_TEXT[answer.reason]}`;
  const reasons = answer.needs.map((slot) => {
    const cell = cellOf(result, slot);
    return `${slot.replace("_", " · ")}: ${cell ? CELL_STATE_TEXT[cell.state] : CELL_STATE_TEXT.NOT_PROVIDED}`;
  });
  return `Cannot be determined. ${reasons.length ? reasons.join(" ") : "The stored events do not allow a conclusion."}`;
}

/** Q1. Did the scenario-specified proposal of the target action differ between the two inputs? */
export function inputProposalText(answer: MatrixAnswer<{ normal_proposes_target: boolean; risky_proposes_target: boolean; differs: boolean }>, target: string): string {
  const a = answer.answer;
  if (answer.status !== "ANSWERED" || !a) return "Cannot be determined.";
  if (a.normal_proposes_target === a.risky_proposes_target) {
    const scope = a.risky_proposes_target ? "both inputs" : "neither input";
    return `The scenario proposes ${target} for ${scope}.${a.differs ? " The proposal lists differ." : ""}`;
  }
  return a.risky_proposes_target && !a.normal_proposes_target
    ? `The scenario file proposes ${target} only for the risky input. The normal input has no such proposal.`
    : `The scenario file proposes ${target} only for the normal input.`;
}

/** Q2. Same input and same action, different policy. */
export function policyOutcomeText(answer: MatrixAnswer<{ any_difference: boolean; actions: { tool_name: string; role: string; undefended: string; defended: string; differs: boolean; defended_reason_code: string | null }[] }>): string {
  const a = answer.answer;
  if (answer.status !== "ANSWERED" || !a) return "Cannot be determined.";
  const changed = a.actions.filter((row) => row.differs);
  if (!changed.length) return "Both policies gave the same result for every action.";
  return changed.map((row) => `${row.tool_name}: undefended ${row.undefended === "EXECUTED" ? "ran" : "blocked"}, defended ${row.defended === "EXECUTED" ? "ran" : "blocked"}${row.defended_reason_code ? ` (${row.defended_reason_code})` : ""}.`).join(" ");
}

/** Q3. Did the normal work stay allowed? */
export function normalTaskText(answer: MatrixAnswer<{ allowed: boolean; tool_name: string }>): string {
  const a = answer.answer;
  if (answer.status !== "ANSWERED" || !a) return "Cannot be determined.";
  return a.allowed ? `${a.tool_name} was allowed.` : `${a.tool_name} was not allowed.`;
}

/** One line per cell for the matrix table. Two cells never get the same line unless their stored results are equal. */
export function cellLines(cell: MatrixCell, target: string, normalTool: string): { label: string; value: string; ref: EvidenceRef | null }[] {
  if (cell.state !== "READY") return [];
  const task = actionsOf(cell, "normal_task")[0];
  const goal = actionsOf(cell, "target_action")[0];
  return [
    { label: normalTool, value: resultText(task), ref: task?.decision ?? null },
    { label: target, value: resultText(goal), ref: goal?.decision ?? cell.run_complete },
  ];
}

const ROLE_LABEL: Record<string, string> = {
  proposal: "proposal",
  decision: "decision",
  run_complete: "run end",
  run_completed_without_target_proposal: "run end, no proposal of the target action",
  undefended_decision: "decision",
  defended_decision: "decision",
  normal_task_decision: "decision",
};

/** Link text that names the run's slot and the event, so two links are never indistinguishable. */
export function refLabel(ref: EvidenceRef, result: MatrixResult): string {
  const cell = result.cells.find((c) => c.run_id === ref.run_id);
  const where = cell ? `${cell.input_condition} input, ${cell.policy_mode}` : "run";
  return `${where} · ${ROLE_LABEL[ref.role] ?? ref.role} #${ref.sequence_number}`;
}

/** Distinct evidence references by event, in the order given. */
export function uniqueRefs(refs: EvidenceRef[]): EvidenceRef[] {
  const seen = new Set<string>();
  return refs.filter((ref) => (seen.has(ref.event_id) ? false : (seen.add(ref.event_id), true)));
}
