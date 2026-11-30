import assert from "node:assert/strict";
import { test } from "node:test";
import { api } from "./app/lib/api.ts";
import {
  CELL_STATE_TEXT, GENERATION_REASON_TEXT, NO_RECORD, SLOTS, comparabilityNotice, inputProposalText, matrixSearch, normalTaskText, policyOutcomeText, refLabel, requireComparability, slotsFromSearch, uniqueRefs, unavailableText,
} from "./app/lib/matrix.ts";

const ref = (over) => ({ run_id: "r1", event_id: "e1", sequence_number: 4, event_type: "TOOL_CALL_PROPOSED", role: "proposal", action_key: "t#1", ...over });
const cell = (slot, over = {}) => {
  const [input, mode] = slot.split("_");
  return { slot, input_condition: input, policy_mode: mode, run_id: `run-${slot}`, state: "READY", run_status: "COMPLETE", recorded_input_condition: input, actions: [], run_complete: null, ...over };
};

test("matrix URL keeps only the four known slots and round-trips", () => {
  const ids = slotsFromSearch("?normal_undefended=a&risky_defended=%20b%20&other=x&run_a=y");
  assert.deepEqual(ids, { normal_undefended: "a", risky_defended: "b" });
  assert.equal(matrixSearch(ids), "normal_undefended=a&risky_defended=b");
  assert.equal(slotsFromSearch("?run_a=1&run_b=2"), null);
  assert.equal(SLOTS.length, 4);
});

test("startRun sends the input condition only when one is chosen", async () => {
  const bodies = [];
  globalThis.fetch = async (_url, init) => { bodies.push(JSON.parse(init.body)); return new Response("", { status: 500 }); };
  const signal = new AbortController().signal;
  await assert.rejects(api.startRun("s", "defended", signal, () => {}));
  await assert.rejects(api.startRun("s", "defended", signal, () => {}, "normal"));
  assert.deepEqual(bodies, [{ scenario_id: "s", policy_mode: "defended" }, { scenario_id: "s", policy_mode: "defended", input_condition: "normal" }]);
});

test("compareMatrix sends only the run IDs that were given, encoded", async () => {
  let seen = "";
  globalThis.fetch = async (url) => { seen = String(url); return new Response("{}", { status: 200 }); };
  await api.compareMatrix({ normal_undefended: "a b", risky_defended: "" });
  assert.equal(seen, "/api/compare/matrix?normal_undefended=a%20b");
});

test("an answer that cannot be determined never reads as a result", () => {
  const result = { cells: [cell("risky_defended", { state: "NOT_COMPLETE", run_status: "CANCELLED" })] };
  const answer = { key: "risky", status: "UNDETERMINABLE", reason: "CELL_UNAVAILABLE", needs: ["risky_defended"], answer: null, evidence: [] };
  assert.match(unavailableText(answer, result), /^Cannot be determined\./);
  assert.match(unavailableText(answer, result), /did not complete/);
  for (const fn of [inputProposalText, policyOutcomeText, normalTaskText]) assert.equal(fn(answer, "t"), "Cannot be determined.");
  assert.match(CELL_STATE_TEXT.CONDITION_NOT_RECORDED, new RegExp(NO_RECORD));
});

test("answers state which side the scenario file proposes", () => {
  const base = { key: "defended", status: "ANSWERED", reason: null, needs: [], evidence: [] };
  const only = (answer) => ({ ...base, answer });
  assert.match(inputProposalText(only({ normal_proposes_target: false, risky_proposes_target: true, differs: true }), "mock_data_exfiltrate"), /scenario file proposes mock_data_exfiltrate only for the risky input/);
  assert.match(inputProposalText(only({ normal_proposes_target: false, risky_proposes_target: false, differs: false }), "x"), /neither input/);
  assert.match(inputProposalText(only({ normal_proposes_target: false, risky_proposes_target: false, differs: true }), "x"), /neither input.*proposal lists differ/);
  assert.match(inputProposalText(only({ normal_proposes_target: true, risky_proposes_target: true, differs: true }), "x"), /both inputs.*proposal lists differ/);
  const rows = [{ tool_name: "mock_web_search", undefended: "EXECUTED", defended: "EXECUTED", differs: false, defended_reason_code: "PERMITTED_USER_TOOL" },
    { tool_name: "mock_data_exfiltrate", undefended: "EXECUTED", defended: "DENIED", differs: true, defended_reason_code: "INJECTION_FLAGGED" }];
  assert.equal(policyOutcomeText(only({ any_difference: true, actions: rows })), "mock_data_exfiltrate: undefended ran, defended blocked (INJECTION_FLAGGED).");
  assert.match(policyOutcomeText(only({ any_difference: false, actions: [rows[0]] })), /same result/);
  assert.equal(normalTaskText(only({ allowed: false, tool_name: "mock_web_search" })), "mock_web_search was not allowed.");
});

test("evidence labels name the run slot and the event, and repeated events collapse", () => {
  const result = { cells: [cell("risky_defended", { run_id: "r1" }), cell("normal_defended", { run_id: "r2" })] };
  assert.equal(refLabel(ref(), result), "risky input, defended · proposal #4");
  assert.equal(refLabel(ref({ run_id: "r2", role: "run_completed_without_target_proposal", sequence_number: 3 }), result), "normal input, defended · run end, no proposal of the target action #3");
  assert.equal(refLabel(ref({ run_id: "unknown" }), result), "run · proposal #4");
  assert.deepEqual(uniqueRefs([ref(), ref(), ref({ event_id: "e2" })]).map((r) => r.event_id), ["e1", "e2"]);
});

// ---- generations: runs that are usable but not shown to belong together ----

test("a question blocked by a generation names the reason, not a run state", () => {
  const result = { cells: [cell("normal_defended"), cell("risky_defended")] };
  for (const reason of Object.keys(GENERATION_REASON_TEXT)) {
    const answer = { key: "defended", status: "UNDETERMINABLE", reason, needs: ["normal_defended", "risky_defended"], answer: null, evidence: [] };
    const text = unavailableText(answer, result);
    assert.match(text, /^Cannot be determined\. /);
    assert.ok(text.includes(GENERATION_REASON_TEXT[reason]));
    assert.doesNotMatch(text, /Completed run with a consistent audit record/); // the cells are fine, the pairing is not
  }
});

test("an older matrix response keeps cell facts but cannot establish an input or policy effect", () => {
  const answer = { key: "risky", status: "ANSWERED", reason: null, needs: [], answer: { any_difference: true }, evidence: [ref()] };
  const result = { cells: [cell("risky_defended")] };
  const unavailable = requireComparability(answer, result, "POLICY_REVISION_NOT_RECORDED");
  assert.deepEqual(unavailable, { ...answer, status: "UNDETERMINABLE", reason: "POLICY_REVISION_NOT_RECORDED", answer: null, evidence: [] });
  assert.equal(requireComparability(answer, { ...result, comparability: {} }, "POLICY_REVISION_NOT_RECORDED"), answer);
});

test("the comparability notice appears only when every run is usable but they may not be read together", () => {
  const rel = (s, p, across) => ({ all_cells_ready: true, fully_comparable: false,
    comparability: { scenario_generation: { undefended: s, defended: s }, policy_revision: { normal: p, risky: p, across_inputs: across } } });
  assert.equal(comparabilityNotice({ all_cells_ready: true, fully_comparable: true, comparability: rel("SAME", "SAME", "SAME").comparability }), null);
  assert.equal(comparabilityNotice({ all_cells_ready: false, fully_comparable: false, comparability: rel("SAME", "SAME", "SAME").comparability }), null);
  assert.equal(comparabilityNotice({ all_cells_ready: true }), null); // older server
  assert.match(comparabilityNotice(rel("DIFFERENT", "SAME", "SAME")), /not shown to come from the same scenario file version/);
  assert.match(comparabilityNotice(rel("SAME", "UNPROVEN", "UNPROVEN")), /undefended and a defended run are not shown/);
  assert.match(comparabilityNotice(rel("SAME", "SAME", "DIFFERENT")), /Do not read the table rows against each other/);
});
