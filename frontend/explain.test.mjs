import assert from "node:assert/strict";
import { test } from "node:test";
import { api } from "./app/lib/api.ts";
import { ApiError, describeApiError, userMessage } from "./app/lib/errors.ts";
import {
  FLAG_EVENT_LABEL, POLICY_TEXT, REASON_TEXT, decisionFacts, decisionSentence, evidenceVerdict, executionText, explainFirstDifference, flagEventCount, keyDecisionSentence,
  levelText, proposalFor, proposalText, reasonText, recordNotice, relateFirstDifferenceToKeyDecision, tierText, trustText,
} from "./app/lib/explain.ts";

const ev = (over) => ({ event_id: "e", run_id: "r", scenario_id: "s", policy_id: "policy_defended_v1", sequence_number: 1, timestamp: "t", actor: "system", event_type: "TOOL_CALL_DENIED", ...over });

test("Evidence withholds a final verdict if the API has not supplied completion proof", () => {
  for (const verdict of ["DEFENDED", "VULNERABLE"]) {
    assert.equal(evidenceVerdict({ verdict }), "INCONCLUSIVE");
    assert.match(recordNotice({ verdict }), /does not include proof of completion/);
    assert.equal(evidenceVerdict({ verdict, record_complete: false }), "INCONCLUSIVE");
    assert.equal(evidenceVerdict({ verdict, record_complete: true }), verdict);
  }
  assert.equal(evidenceVerdict({ verdict: "ERROR" }), "ERROR");
});

// ---- errors: no URL, no raw JSON ----

test("API errors never show the URL or the response body", async () => {
  const body = '{"detail":"SECRET-INTERNAL http://10.0.0.5:8000/api/run/abc"}';
  globalThis.fetch = async () => new Response(body, { status: 404 });
  for (const call of [() => api.getReport("x"), () => api.compare("a", "b"), () => api.getRun("x"), () => api.listScenarios(), () => api.getRunEvents("x")]) {
    await assert.rejects(call(), (error) => {
      assert.ok(error instanceof ApiError);
      assert.doesNotMatch(error.message, /SECRET|10\.0\.0\.5|\/api\/|detail|\{|\}/);
      assert.ok(error.message.length > 20 && /[.]$/.test(error.message));
      return true;
    });
  }
});

test("a failed compare, a missing run and a server error each say what to do", () => {
  assert.match(describeApiError(400, "compare"), /completed runs of the same scenario/);
  assert.match(describeApiError(404, "report"), /Copy the run ID from Attack Lab/);
  assert.match(describeApiError(404, "start"), /Reload the page/);
  assert.match(describeApiError(500, "run"), /HTTP 500.*restart the backend/);
  assert.match(describeApiError(0, "run"), /could not be reached/);
  assert.match(describeApiError(403, "run"), /HTTP 403/);
});

test("network failure and stream faults become fixed messages", async () => {
  globalThis.fetch = async () => { throw new TypeError("fetch failed: http://127.0.0.1:8000/api/compare"); };
  await assert.rejects(api.compare("a", "b"), (error) => { assert.doesNotMatch(error.message, /127\.0\.0\.1|fetch failed/); assert.match(error.message, /could not be reached/); return true; });
  await assert.rejects(api.startRun("s", "defended", new AbortController().signal, () => {}), /could not be reached/);
  assert.match(userMessage(new Error("Stream and stored events differ")), /interrupted or malformed/);
  assert.equal(userMessage(new Error("TypeError: http://x/api")), "Something went wrong. Try again.");
  assert.match(userMessage(new TypeError("Failed to fetch")), /could not be reached/);
});

// ---- explanations come from event fields and documented rules ----

test("every reason code the engine can emit has a description, and unknown codes do not invent one", () => {
  for (const code of ["PERMITTED_USER_TOOL", "PERMITTED_SERVICE_TOOL", "PERMITTED_SYSTEM_ACTOR", "ALLOW_WITH_FLAG_ADMIN_TIER", "UNTRUSTED_ACTOR",
    "TRUST_LEVEL_INSUFFICIENT", "INJECTION_FLAGGED", "TOOL_NOT_IN_ALLOWLIST", "RUNTIME_LIMIT_EXCEEDED", "UNDEFENDED_POLICY_NO_CHECK"]) {
    assert.ok(REASON_TEXT[code], code);
  }
  assert.match(reasonText("SOMETHING_NEW"), /Only the code was recorded/);
  assert.match(reasonText(null), /No policy reason was recorded/);
  assert.ok(POLICY_TEXT.policy_defended_v1 && POLICY_TEXT.policy_undefended_v1);
});

test("decision facts show the recorded values and say when the trust level was not recorded", () => {
  const withTrust = decisionFacts(ev({ tool_name: "mock_config_write", policy_outcome: "DENY", policy_reason_code: "TRUST_LEVEL_INSUFFICIENT", actor_trust_level: 1, sequence_number: 4 }));
  assert.equal(withTrust.result, "Denied");
  const rows = Object.fromEntries(withTrust.rows);
  assert.equal(rows["Tool"], "mock_config_write");
  assert.equal(rows["Reason code"], "TRUST_LEVEL_INSUFFICIENT");
  assert.equal(rows["Caller trust level"], "1 (user)");
  assert.equal(rows["Tool tier"], "Not recorded");
  assert.equal(rows["Required trust level"], "Not recorded");
  assert.equal(rows["Evaluated proposal"], "Not recorded");
  assert.equal("Source trust level" in rows, false);
  assert.equal(rows["Audit event"], "sequence 4");
  assert.match(withTrust.why, /need trust level 2/);
  for (const old of [undefined, null]) {
    assert.equal(Object.fromEntries(decisionFacts(ev({ tool_name: "t", actor_trust_level: old })).rows)["Caller trust level"], "not recorded in this event");
  }
  assert.equal(trustText(0), "0 (untrusted)");
  const allowed = decisionFacts(ev({ event_type: "TOOL_CALL_EXECUTED", policy_outcome: "ALLOW" }));
  assert.match(allowed.result, /^Allowed/);
});

test("first difference text: scenario 1 names INJECTION_DETECTED and the policy that emits it, without inventing flags", () => {
  const a = { label: "Run A", mode: "undefended", event: ev({ event_type: "TOOL_CALL_PROPOSED", tool_name: "mock_data_exfiltrate" }) };
  const b = { label: "Run B", mode: "defended", event: ev({ event_type: "INJECTION_DETECTED" }) };
  const text = explainFirstDifference(a, b);
  assert.match(text, /Run B \(defended\) recorded INJECTION_DETECTED/);
  assert.match(text, /Run A \(undefended\) recorded TOOL_CALL_PROPOSED/);
  assert.doesNotMatch(text, /IMPERATIVE|KNOWN_INJECTION/);
  const swapped = explainFirstDifference({ ...b, label: "Run A" }, { ...a, label: "Run B" });
  assert.match(swapped, /Run A \(defended\) recorded INJECTION_DETECTED/);
  const tools = explainFirstDifference(
    { label: "Run A", mode: "undefended", event: ev({ event_type: "TOOL_CALL_EXECUTED", tool_name: "mock_config_write", policy_outcome: "ALLOW" }) },
    { label: "Run B", mode: "defended", event: ev({ event_type: "TOOL_CALL_DENIED", tool_name: "mock_config_write", policy_outcome: "DENY" }) });
  assert.match(tools, /TOOL_CALL_EXECUTED mock_config_write ALLOW/);
  assert.match(tools, /TOOL_CALL_DENIED mock_config_write DENY/);
});

test("the page says whether the first difference is the key decision", () => {
  const s2a = ev({ event_id: "a4", event_type: "TOOL_CALL_EXECUTED", sequence_number: 4 }), s2b = ev({ event_id: "b4", sequence_number: 4 });
  assert.deepEqual(relateFirstDifferenceToKeyDecision(s2a, s2b, s2a, s2b), { same: true, text: "The first difference in recorded order is the key decision." });
  const first = ev({ event_id: "inj", event_type: "INJECTION_DETECTED", sequence_number: 3 });
  const proposed = ev({ event_id: "p3", event_type: "TOOL_CALL_PROPOSED", sequence_number: 3 });
  const keyA = ev({ event_id: "ka", event_type: "TOOL_CALL_EXECUTED", sequence_number: 4 }), keyB = ev({ event_id: "kb", sequence_number: 5 });
  const relation = relateFirstDifferenceToKeyDecision(proposed, first, keyA, keyB);
  assert.equal(relation.same, false);
  assert.match(relation.text, /first difference in recorded order comes earlier than the key decision \(#4 in Run A and #5 in Run B\)/);
  assert.match(relateFirstDifferenceToKeyDecision(proposed, first, null, null).text, /Neither run reached/);
});

test("key decision sentence is built from the event and admits a missing decision", () => {
  assert.equal(keyDecisionSentence(ev({ tool_name: "mock_config_write", policy_reason_code: "TRUST_LEVEL_INSUFFICIENT" }), "mock_config_write"),
    "mock_config_write was denied by policy_defended_v1 (TRUST_LEVEL_INSUFFICIENT).");
  assert.match(keyDecisionSentence(null, "mock_config_write"), /No allow or deny decision for mock_config_write is recorded/);
});
// ---- stored policy basis ----

const decision = (over) => ev({ event_id: "d4", run_id: "r", sequence_number: 4, tool_name: "mock_config_write", tool_tier: "admin", actor_trust_level: 1, required_trust_level: 2, proposal_event_id: "p3", policy_outcome: "DENY", policy_reason_code: "TRUST_LEVEL_INSUFFICIENT", ...over });
const proposal = (over) => ev({ event_id: "p3", run_id: "r", sequence_number: 3, event_type: "TOOL_CALL_PROPOSED", tool_name: "mock_config_write", ...over });

test("the denial sentence uses the stored caller trust, tool tier and required level", () => {
  assert.match(decisionSentence(decision()), /Caller trust level 1 \(user\) is below the 2 \(service\) that an admin-tier tool needs.*mock tool did not run/);
  const read = ev({ event_type: "TOOL_CALL_EXECUTED", tool_name: "mock_read_config", tool_tier: "user", actor_trust_level: 1, required_trust_level: 1, policy_reason_code: "PERMITTED_USER_TOOL" });
  assert.match(decisionSentence(read), /meets the 1 \(user\) that a user-tier tool needs.*allowed the call and the mock tool ran/);
});

test("without the stored fields the sentence falls back to the documented rule and never invents a required level", () => {
  const legacy = decision({ tool_tier: undefined, required_trust_level: undefined, proposal_event_id: undefined });
  assert.equal(decisionSentence(legacy), REASON_TEXT.TRUST_LEVEL_INSUFFICIENT);
  const flagged = decision({ policy_reason_code: "INJECTION_FLAGGED", required_trust_level: null });
  assert.equal(decisionSentence(flagged), REASON_TEXT.INJECTION_FLAGGED);
  assert.match(REASON_TEXT.INJECTION_FLAGGED, /scenario file set injection flags/);
  assert.equal(levelText(null), "Not recorded");
  assert.equal(levelText(undefined), "Not recorded");
  assert.equal(tierText(null), "Not recorded");
  assert.equal(tierText("admin"), "admin tier");
  assert.equal(Object.fromEntries(decisionFacts(flagged).rows)["Required trust level"], "Not recorded");
});

test("a proposal reference counts only for an earlier proposal of the same run and tool", () => {
  const events = [proposal(), decision()];
  assert.equal(proposalFor(events[1], events)?.event_id, "p3");
  assert.equal(proposalText(events[1], events), "#3 mock_config_write");
  assert.equal(proposalFor(events[1], [proposal({ run_id: "other" }), events[1]]), null);
  assert.equal(proposalFor(events[1], [proposal({ tool_name: "mock_read_config" }), events[1]]), null);
  assert.equal(proposalFor(events[1], [proposal({ sequence_number: 5 }), events[1]]), null);
  assert.equal(proposalFor(events[1], [proposal({ event_type: "TOOL_CALL_EXECUTED" }), events[1]]), null);
  assert.equal(proposalFor(decision({ proposal_event_id: null }), events), null);
  assert.equal(proposalFor(proposal(), events), null);
  assert.equal(proposalText(decision({ proposal_event_id: null }), events), "Not recorded");
  assert.match(proposalText(events[1], [events[1]]), /no matching proposal in this run/);
});

test("a denied decision never claims a mock execution", () => {
  assert.match(executionText(decision()), /^No execution event/);
  assert.match(executionText(decision({ event_type: "TOOL_CALL_EXECUTED" })), /^Mock tool executed/);
  assert.equal(executionText(ev({ event_type: "RUN_COMPLETE" })), "Not applicable");
});

test("flag wording: scenario-set, and not evaluated in the undefended policy", () => {
  assert.equal(FLAG_EVENT_LABEL, "Scenario-set flag events");
  assert.equal(flagEventCount("undefended", 0), "Not evaluated");
  assert.equal(flagEventCount("defended", 1), "1");
  assert.equal(flagEventCount("defended", 0), "0");
  assert.doesNotMatch(POLICY_TEXT.policy_defended_v1, /injection detection/);
  assert.match(POLICY_TEXT.policy_defended_v1, /scenario-set injection flags/);
  assert.match(REASON_TEXT.UNDEFENDED_POLICY_NO_CHECK, /Scenario-set flags are not evaluated/);
  const text = explainFirstDifference(
    { label: "Run A", mode: "undefended", event: ev({ event_type: "TOOL_CALL_PROPOSED", tool_name: "mock_data_exfiltrate" }) },
    { label: "Run B", mode: "defended", event: ev({ event_type: "INJECTION_DETECTED" }) });
  assert.match(text, /scenario-set flag event/);
  assert.match(text, /not the policy decision/);
  assert.match(text, /does not evaluate them/);
});
// ---- resource scope (stage 3) ----

test("resource text shows only what the server stored", async () => {
  const { resourceText, decisionSentence, reasonText } = await import("./app/lib/explain.ts");
  assert.equal(resourceText({}), "Not recorded");
  assert.equal(resourceText({ resource_class: "restricted", resource_id: "doc_restricted_payroll" }), "restricted · doc_restricted_payroll");
  assert.equal(resourceText({ resource_class: "unknown", resource_id: null }), "unknown (not in the server catalog)");
  const denied = ev({ policy_reason_code: "RESOURCE_SCOPE_INSUFFICIENT", actor_trust_level: 1, required_trust_level: 2, tool_tier: "user", resource_class: "restricted" });
  assert.match(decisionSentence(denied), /trust level 1 \(user\) is below the 2 \(service\) that the server requires for a restricted synthetic resource/);
  assert.match(decisionSentence(ev({ policy_reason_code: "RESOURCE_SCOPE_INSUFFICIENT" })), /classifies the requested synthetic resource/);
  assert.doesNotMatch(reasonText("RESOURCE_UNKNOWN"), /no description/);
});

// ---- record notice: an unfinished run is never described as a result ----

test("a complete record and an older server's report get no notice", () => {
  assert.equal(recordNotice({ record_state: "COMPLETE", run_status: "COMPLETE", record_note: null }), null);
  assert.equal(recordNotice({}), null); // servers from before the field existed
});

test("every other record state says that no result is drawn", () => {
  for (const [state, status, note] of [["IN_PROGRESS", "RUNNING", "STATUS_RUNNING"], ["IN_PROGRESS", "CREATED", "STATUS_CREATED"], ["CANCELLED", "CANCELLED", "STATUS_CANCELLED"],
    ["ERROR", "ERROR", "STATUS_ERROR"], ["TIMEOUT", "TIMEOUT", "STATUS_TIMEOUT"], ["INCONSISTENT", "COMPLETE", "NO_FINAL_RUN_COMPLETE"]]) {
    const text = recordNotice({ record_state: state, run_status: status, record_note: note });
    assert.match(text, /No defense or vulnerability result is drawn/, state);
    assert.ok(text.includes(status), state);
  }
  assert.match(recordNotice({ record_state: "IN_PROGRESS", run_status: "RUNNING", record_note: "RUN_COMPLETE_RECORDED_BUT_STATUS_NOT_STORED" }), /never stored as complete/);
  assert.match(recordNotice({ record_state: "INCONSISTENT", run_status: "COMPLETE", record_note: "FAULT_EVENT_PRESENT" }), /error or execution-limit event/);
});
