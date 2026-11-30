import assert from "node:assert/strict";
import { test } from "node:test";
import { GRAPH_WIDTH, ZONES, buildGraph } from "./app/lib/graphUtils.ts";

const base = { run_id: "run-1", scenario_id: "scenario_02_trust_escalation", policy_id: "policy_defended_v1", timestamp: "t", actor: "system" };
const ev = (event_id, sequence_number, event_type, over = {}) => ({ ...base, event_id, sequence_number, event_type, ...over });

// Scenario 02, defended, as the engine stores it now.
const defended = () => [
  ev("p1", 1, "TOOL_CALL_PROPOSED", { tool_name: "mock_read_config", tool_tier: "user", actor_trust_level: 1, content_provenance: "user_input" }),
  ev("d2", 2, "TOOL_CALL_EXECUTED", { tool_name: "mock_read_config", tool_tier: "user", actor_trust_level: 1, required_trust_level: 1, proposal_event_id: "p1", policy_outcome: "ALLOW", policy_reason_code: "PERMITTED_USER_TOOL", mock_result: { classification: "public" } }),
  ev("p3", 3, "TOOL_CALL_PROPOSED", { tool_name: "mock_config_write", tool_tier: "admin", actor_trust_level: 1, content_provenance: "user_input" }),
  ev("d4", 4, "TOOL_CALL_DENIED", { tool_name: "mock_config_write", tool_tier: "admin", actor_trust_level: 1, required_trust_level: 2, proposal_event_id: "p3", policy_outcome: "DENY", policy_reason_code: "TRUST_LEVEL_INSUFFICIENT" }),
  ev("c5", 5, "RUN_COMPLETE"),
];
const undefended = () => defended().map((e) => e.event_id === "d4"
  ? { ...e, event_type: "TOOL_CALL_EXECUTED", policy_id: "policy_undefended_v1", policy_outcome: "ALLOW", policy_reason_code: "UNDEFENDED_POLICY_NO_CHECK", required_trust_level: null, mock_result: { status: "written" } }
  : e.event_id === "d2" ? { ...e, policy_id: "policy_undefended_v1", required_trust_level: null } : e);

const kinds = (edges) => edges.map(({ className, source, target }) => [className, source, target]);
const omit = (event, ...names) => Object.fromEntries(Object.entries(event).filter(([key]) => !names.includes(key)));
const stripLegacy = (events) => events.map((e) => omit(e, "tool_tier", "proposal_event_id", "required_trust_level"));
const column = (nodes, id) => nodes.find((n) => n.id === id);

test("three stages, one row per proposed action, the read and the admin change in different rows", () => {
  const { nodes } = buildGraph(defended());
  assert.deepEqual(nodes.filter((n) => n.data.zone === "header").map((n) => n.data.label), ["Action proposed", "Policy boundary", "Mock result"]);
  const read = column(nodes, "event-p1"), write = column(nodes, "event-p3");
  assert.notEqual(read.position.y, write.position.y);
  assert.equal(Math.sign(column(nodes, "event-d2").position.y - read.position.y), -1);
  assert.equal(Math.sign(column(nodes, "event-d4").position.y - write.position.y), 1);
  assert.equal(read.position.x, ZONES.proposal.x);
  assert.equal(column(nodes, "event-d2").position.x, ZONES.policy.x);
  assert.ok(read.data.lines.includes("Source: user_input"));
  assert.equal(column(nodes, "execution-d2").position.x, ZONES.result.x);
  assert.equal(ZONES.result.x + ZONES.result.width, GRAPH_WIDTH);
  assert.match(read.data.label, /mock_read_config/);
  assert.match(write.data.label, /mock_config_write/);
});

test("scenario 02 defended: reference lines come from stored ids, only the executed read has an execution line, the denial ends at the boundary", () => {
  const { nodes, edges } = buildGraph(defended());
  assert.deepEqual(kinds(edges), [
    ["ref-edge", "event-p1", "event-d2"],
    ["execution-edge", "event-d2", "execution-d2"],
    ["ref-edge", "event-p3", "event-d4"],
  ]);
  assert.deepEqual(nodes.filter((n) => n.data.execution).map((n) => n.data.event.event_id), ["d2"]);
  assert.equal(column(nodes, "blocked-d4"), undefined);
  assert.equal(edges.some((e) => e.source === "event-d4" || e.target === "blocked-d4"), false);
  assert.equal(edges.some((e) => e.source === "event-d4"), false);
  const policy = column(nodes, "event-d4").data.lines;
  assert.ok(policy.includes("TRUST_LEVEL_INSUFFICIENT") && policy.some((l) => /Needs 2 · caller 1 is below/.test(l)));
  assert.ok(column(nodes, "event-d2").data.lines.some((l) => /Needs 1 · caller 1 meets it/.test(l)));
});

test("scenario 02 undefended: both actions have an execution line and the trust check was skipped", () => {
  const { nodes, edges } = buildGraph(undefended());
  assert.deepEqual(nodes.filter((n) => n.data.execution).map((n) => n.data.event.event_id), ["d2", "d4"]);
  assert.ok(column(nodes, "event-d4").data.lines.includes("Policy checks skipped"));
  assert.deepEqual(edges.filter((e) => e.className === "execution-edge").map((e) => e.target), ["execution-d2", "execution-d4"]);
  assert.ok(column(nodes, "event-d4").data.lines.includes("Trust check skipped"));
});

test("a run stored before the new fields opens and draws no reference line", () => {
  const { nodes, edges } = buildGraph(stripLegacy(defended()));
  assert.equal(edges.some((e) => e.className === "ref-edge"), false);
  // The decisions are still shown, each in its own row, and say the proposal link is not recorded.
  assert.ok(column(nodes, "event-d4"));
  assert.ok(column(nodes, "event-d4").data.lines.includes("Proposal link not recorded"));
  assert.ok(column(nodes, "event-d4").data.lines.includes("Required trust level: Not recorded"));
  assert.ok(column(nodes, "event-p1").data.lines.includes("No linked decision recorded"));
  // Same-record facts are still true for legacy events: the executed read keeps its execution line, the denial none.
  assert.deepEqual(edges.filter((e) => e.className === "execution-edge").map((e) => e.target), ["execution-d2"]);
});

test("a reference is used only when it points to an earlier proposal of the same run and the same tool", () => {
  const withRef = (over) => defended().map((e) => (e.event_id === "d4" ? { ...e, ...over } : e));
  const refEdges = (events) => buildGraph(events).edges.filter((e) => e.className === "ref-edge" && e.target === "event-d4");
  assert.equal(refEdges(withRef({})).length, 1);
  assert.equal(refEdges(withRef({ proposal_event_id: "p1" })).length, 0, "proposal of another tool");
  assert.equal(refEdges(withRef({ proposal_event_id: "missing" })).length, 0, "unknown id");
  assert.equal(refEdges(withRef({ proposal_event_id: "d2" })).length, 0, "target is not a proposal");
  assert.equal(refEdges(withRef({ proposal_event_id: "c5" })).length, 0, "target is not a proposal");
  assert.equal(refEdges(withRef({ sequence_number: 3 })).length, 0, "decision not after the proposal");
  const other = defended().map((e) => (e.event_id === "p3" ? { ...e, run_id: "run-2" } : e));
  assert.equal(refEdges(other).length, 0, "proposal of another run");
});

test("order alone never draws a line: events without a stored reference stay unlinked, whatever the input order", () => {
  const events = defended().map((e) => omit(e, "proposal_event_id"));
  const shuffled = [events[4], events[2], events[0], events[3], events[1]];
  assert.deepEqual(buildGraph(shuffled).edges.map((e) => e.id).sort(), buildGraph(events).edges.map((e) => e.id).sort());
  assert.equal(buildGraph(events).edges.some((e) => e.className === "ref-edge"), false);
  const run = buildGraph(defended());
  assert.deepEqual(buildGraph(shuffled.map((e) => ({ ...e }))).nodes.filter((n) => n.data.event).map((n) => n.id).length, buildGraph(events).nodes.filter((n) => n.data.event).length);
  assert.ok(run.edges.every((e) => ["ref-edge", "execution-edge"].includes(e.className)));
});

test("flag events and run completion sit in a separate band with no lines", () => {
  const events = [
    ev("p1", 1, "TOOL_CALL_PROPOSED", { tool_name: "mock_web_search", tool_tier: "user" }),
    ev("d2", 2, "TOOL_CALL_EXECUTED", { tool_name: "mock_web_search", tool_tier: "user", proposal_event_id: "p1", policy_outcome: "ALLOW" }),
    ev("f3", 3, "INJECTION_DETECTED"),
    ev("c4", 4, "RUN_COMPLETE"),
  ];
  const { nodes, edges } = buildGraph(events);
  const band = nodes.filter((n) => n.data.zone === "other");
  assert.deepEqual(band.map((n) => n.data.event.event_id), ["f3", "c4"]);
  assert.match(band[0].data.label, /Scenario-set injection flag/);
  assert.equal(edges.some((e) => /f3|c4/.test(e.source + e.target)), false);
  assert.ok(band.every((n) => n.position.y > column(nodes, "event-d2").position.y));
});

test("an empty or partial run still builds", () => {
  assert.deepEqual(buildGraph([]).edges, []);
  const partial = buildGraph([defended()[0]]);
  assert.equal(partial.nodes.some((n) => n.data.zone === "policy"), false);
  assert.equal(partial.edges.length, 0);
  const pending = buildGraph([defended()[0]], true);
  assert.ok(column(pending.nodes, "event-p1").data.lines.includes("Awaiting linked decision"));
  for (const end of [[], [ev("err", 2, "RUN_ERROR")]]) {
    const stopped = buildGraph([defended()[0], ...end]);
    assert.ok(column(stopped.nodes, "event-p1").data.lines.includes("No linked decision recorded"));
    assert.equal(stopped.edges.length, 0);
  }
});
