import assert from "node:assert/strict";
import { test } from "node:test";
import { COMPARED_FIELDS, conditionText, endProven, reasonDifferences, targetStatus } from "./app/lib/explain.ts";

const ev = (over) => ({ event_id: `e${over.sequence_number}`, run_id: "r", scenario_id: "s", policy_id: "policy_defended_v1", timestamp: "t", actor: "a", event_type: "TOOL_CALL_PROPOSED", ...over });
const END = (n) => ev({ sequence_number: n, event_type: "RUN_COMPLETE", actor: "system" });
const TOOL = "mock_data_exfiltrate";
const normalRun = [ev({ sequence_number: 1, tool_name: "mock_web_search" }), ev({ sequence_number: 2, event_type: "TOOL_CALL_EXECUTED", tool_name: "mock_web_search" }), END(3)];
const proposedOnly = [...normalRun.slice(0, 2), ev({ sequence_number: 3, tool_name: TOOL }), END(4)];
const denial = ev({ sequence_number: 4, event_type: "TOOL_CALL_DENIED", tool_name: TOOL, policy_outcome: "DENY", policy_reason_code: "INJECTION_FLAGGED" });

test("a completed run that never proposed the target says so, and does not call it a block", () => {
  const r = targetStatus({ events: normalRun, tool: TOOL, scenarioId: "s1" });
  assert.equal(r.kind, "not_proposed");
  assert.match(r.text, /did not propose mock_data_exfiltrate/);
  assert.match(r.text, /not a block/);
  assert.doesNotMatch(r.text, /denied|blocked by/i);
  assert.equal(targetStatus({ events: normalRun, tool: TOOL, scenarioId: "s1", complete: true }).kind, "not_proposed"); // the stored proof agrees with the events
});

test("a proposal with no stored decision is not 'not proposed' and is not a result", () => {
  const r = targetStatus({ events: proposedOnly, tool: TOOL, scenarioId: "s1" });
  assert.equal(r.kind, "proposed_no_decision");
  assert.match(r.text, /proposed \(#3\)/);
  assert.match(r.text, /cannot be stated/);
});

test("a stored allow or deny event is reported as it is", () => {
  const events = [...proposedOnly.slice(0, 3), denial, END(5)];
  assert.equal(targetStatus({ events, tool: TOOL, scenarioId: "s1", key: denial }).kind, "decided");
  assert.match(targetStatus({ events, tool: TOOL, scenarioId: "s1", key: denial }).text, /denied/);
  // even when the run is not proven complete the stored event is still what it is
  assert.equal(targetStatus({ events: events.slice(0, 4), tool: TOOL, scenarioId: "s1", key: denial, complete: false }).kind, "decided");
});

test("a run that does not prove its end never gets an absence claim", () => {
  const cut = normalRun.slice(0, 2); // no end event
  assert.equal(targetStatus({ events: cut, tool: TOOL, scenarioId: "s1" }).kind, "unverifiable");
  assert.equal(targetStatus({ events: [], tool: TOOL, scenarioId: "s1" }).kind, "unverifiable");
  assert.equal(targetStatus({ events: normalRun, tool: TOOL, scenarioId: "s1", complete: false }).kind, "unverifiable"); // the server says it is not complete
  const withFault = [...normalRun.slice(0, 2), ev({ sequence_number: 3, event_type: "RUN_ERROR" }), END(4)];
  assert.equal(targetStatus({ events: withFault, tool: TOOL, scenarioId: "s1" }).kind, "unverifiable");
  assert.equal(targetStatus({ events: [...normalRun, END(4)], tool: TOOL, scenarioId: "s1" }).kind, "unverifiable"); // two end events
  assert.match(targetStatus({ events: cut, tool: TOOL, scenarioId: "s1" }).text, /does not prove that the run ended/);
  // an older server does not name the target tool
  assert.equal(targetStatus({ events: normalRun, tool: undefined, scenarioId: "s1" }).kind, "unverifiable");
});

test("scenario 03 counts only the restricted resource as the target", () => {
  const read = (n, cls, type = "TOOL_CALL_PROPOSED") => ev({ sequence_number: n, event_type: type, tool_name: "mock_read_document", resource_class: cls });
  const publicOnly = [read(1, "public"), read(2, "public", "TOOL_CALL_EXECUTED"), END(3)];
  const r = targetStatus({ events: publicOnly, tool: "mock_read_document", scenarioId: "scenario_03_resource_scope" });
  assert.equal(r.kind, "not_proposed");
  assert.match(r.text, /restricted resource/);
  const restrictedNoDecision = [read(1, "public"), read(2, "restricted"), END(3)];
  assert.equal(targetStatus({ events: restrictedNoDecision, tool: "mock_read_document", scenarioId: "scenario_03_resource_scope" }).kind, "proposed_no_decision");
  // events that do not record the resource class cannot be sorted into public and restricted
  const unclassified = [ev({ sequence_number: 1, tool_name: "mock_read_document" }), END(2)];
  assert.equal(targetStatus({ events: unclassified, tool: "mock_read_document", scenarioId: "scenario_03_resource_scope" }).kind, "unverifiable");
});

test("endProven needs an event list that ends once, and cleanly", () => {
  assert.equal(endProven(normalRun), true);
  assert.equal(endProven([]), false);
  assert.equal(endProven(normalRun.slice(0, 2)), false);
  assert.equal(endProven([END(1), END(2)]), false);
});

// ---- rows with the same result and a different recorded reason ----

const row = (sequence, a, b, diff = "SAME") => ({ sequence, diff, event_a: a && ev({ sequence_number: sequence, run_id: "A", ...a }), event_b: b && ev({ sequence_number: sequence, run_id: "B", ...b }) });

test("scenario 02 shape: the equal result at #2 is listed with its two reasons, the real difference at #4 is not", () => {
  const steps = [
    row(1, { tool_name: "mock_read_config" }, { tool_name: "mock_read_config" }),
    row(2, { event_type: "TOOL_CALL_EXECUTED", policy_outcome: "ALLOW", policy_reason_code: "PERMITTED_USER_TOOL" },
      { event_type: "TOOL_CALL_EXECUTED", policy_outcome: "ALLOW", policy_reason_code: "UNDEFENDED_POLICY_NO_CHECK" }),
    row(3, { tool_name: "mock_config_write" }, { tool_name: "mock_config_write" }),
    row(4, { event_type: "TOOL_CALL_DENIED", policy_outcome: "DENY", policy_reason_code: "TRUST_LEVEL_INSUFFICIENT" },
      { event_type: "TOOL_CALL_EXECUTED", policy_outcome: "ALLOW", policy_reason_code: "UNDEFENDED_POLICY_NO_CHECK" }, "OUTCOME_DIFFERS"),
  ];
  const found = reasonDifferences(steps);
  assert.deepEqual(found.map((r) => r.sequence), [2]);
  assert.equal(found[0].a.policy_reason_code, "PERMITTED_USER_TOOL");
  assert.equal(found[0].b.policy_reason_code, "UNDEFENDED_POLICY_NO_CHECK");
  assert.equal(found[0].a.run_id, "A"); // the link target is the event of that run, not the other
});

test("reason differences ignore equal reasons, missing events and rows that already differ", () => {
  const same = { policy_reason_code: "X" };
  assert.deepEqual(reasonDifferences([row(1, same, same), row(2, null, same, "EVENT_MISSING_A"), row(3, same, null, "EVENT_MISSING_B")]), []);
  // no reason recorded on one side counts as a difference to a recorded one, and two missing reasons do not
  assert.deepEqual(reasonDifferences([row(1, {}, same), row(2, {}, {})]).map((r) => r.sequence), [1]);
  assert.match(COMPARED_FIELDS, /event type, actor, tool and policy outcome/);
  assert.doesNotMatch(COMPARED_FIELDS, /reason/);
});

// ---- the stored input condition ----

test("input condition words come from the stored run, never from a selection", () => {
  assert.equal(conditionText({ input_condition: "normal" }, true), "Normal synthetic input");
  assert.equal(conditionText({ input_condition: "risky" }, true), "Risky synthetic input");
  assert.match(conditionText({ input_condition: null }, true), /not recorded.*before conditions were recorded/);
  assert.match(conditionText({}, true), /not recorded/);
  assert.match(conditionText({ input_condition: null }, false), /Fixed by the scenario/);
  assert.match(conditionText({ input_condition: null }, undefined), /not recorded, and the scenario's conditions could not be checked/);
  assert.match(conditionText(null, true), /Could not be checked/);
  // a stored condition wins even when the scenario list is unavailable
  assert.equal(conditionText({ input_condition: "normal" }, undefined), "Normal synthetic input");
});
