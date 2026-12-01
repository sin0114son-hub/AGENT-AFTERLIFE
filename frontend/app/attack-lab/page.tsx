"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import "./attack-lab.css";
import { api } from "../lib/api";
import { userMessage } from "../lib/errors";
import { decisionSentence, isDecision, proposalFor, recordNotice, targetStatus } from "../lib/explain";
import { INPUT_LABEL, SLOTS, matrixSearch } from "../lib/matrix";
import type { InputCondition, MatrixSlot, PolicyMode, Report, ScenarioSummary } from "../lib/types";
import { useSimulation } from "../lib/useSimulation";
import { POLICY_MODES, isRunId, labSearch, resolveSettings, sameAsSettings, sanitizeCompleted, trialKey, type Setup } from "./labState";
import RunRecord, { eventQuery } from "./RunRecord";
import { actionName, SCENARIO_BRIEFS } from "./scenarioBrief";

const POLICY_LABEL = { defended: "Defended", undefended: "Undefended" };
const STORE_KEY = "afterlife.attack-lab.completed.v1";

/*
 * Two things live on this page and are never mixed:
 * - the settings (scenario, input, policy): what the next Start will run. Mirrored in the URL (scenario, input, policy).
 * - the shown run: one stored run, named by `run=` in the URL. Its conditions (`setup`) come from the setup that
 *   started it in this tab or from its stored record. They are never read from the settings.
 * Next keeps this page's state when you leave it and run its effects again when you return (Cache Components, Activity),
 * so nothing here may reset the settings from the URL more than once per mount.
 */
export default function AttackLabPage() {
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([]);
  const [scenarioId, setScenarioId] = useState("");
  const [mode, setMode] = useState<PolicyMode>("defended");
  const [inputChoice, setInputChoice] = useState<InputCondition>();
  const [ready, setReady] = useState(false);
  const [scenarioError, setScenarioError] = useState("");
  const [report, setReport] = useState<Report>();
  const [reportError, setReportError] = useState("");
  const [selectedEventId, setSelectedEventId] = useState<string>();
  const [copyMessage, setCopyMessage] = useState("");
  const [completed, setCompleted] = useState<Record<string, string>>({});
  const [setup, setSetup] = useState<Setup>();
  const [fromStore, setFromStore] = useState(false);
  const [restoreNote, setRestoreNote] = useState("");
  const initialised = useRef(false);
  const [sim, controls] = useSimulation();
  const restoreRun = controls.restore; // stable; the controls object itself is new on every render

  useEffect(() => {
    let active = true;
    api.listScenarios().then(async (list) => {
      if (!active) return;
      setScenarios(list);
      if (initialised.current) return; // returning to this page: keep the settings the reader chose
      const { settings, run } = resolveSettings(window.location.search, list);
      setScenarioId(settings.scenario);
      setMode(settings.mode);
      setInputChoice(settings.input);
      try { setCompleted(sanitizeCompleted(JSON.parse(window.sessionStorage.getItem(STORE_KEY) ?? "{}"))); } catch { /* storage unavailable */ }
      if (!run) {
        initialised.current = true;
        setReady(true);
        return;
      }
      try {
        const [stored, events] = await Promise.all([api.getRun(run), api.getRunEvents(run)]);
        if (!active) return;
        if (stored.run_id !== run || events.some((event) => event.run_id !== run)) {
          setRestoreNote("The stored record did not match the run named in this link.");
          return;
        }
        const known = list.find((s) => s.scenario_id === stored.scenario_id);
        const input = stored.input_condition ?? undefined;
        setSetup({ scenario: stored.scenario_id, mode: stored.policy_mode, input, inputRecorded: !(known?.input_conditions?.length) || !!input });
        setFromStore(true);
        restoreRun(stored, events);
      } catch (error: unknown) {
        if (active) setRestoreNote(`The stored run named in this link cannot be shown. ${userMessage(error, "run")}`);
      } finally {
        if (active) {
          initialised.current = true;
          setReady(true);
        }
      }
    }).catch((error: unknown) => {
      if (active) setScenarioError(userMessage(error, "scenarios"));
    });
    return () => { active = false; };
  }, [restoreRun]);

  const scenario = scenarios.find((s) => s.scenario_id === scenarioId);
  const conditions = scenario?.input_conditions ?? [];
  const input = inputChoice && conditions.includes(inputChoice) ? inputChoice : scenario?.default_input_condition ?? conditions[0];

  // The URL mirrors the settings and the shown run. replaceState: no new history entry per click.
  useEffect(() => {
    if (!ready) return;
    const search = `?${labSearch({ scenario: scenarioId, mode, input: input ?? undefined }, sim.runId ?? undefined)}`;
    if (window.location.search !== search) window.history.replaceState(null, "", `${window.location.pathname}${search}`);
  }, [ready, scenarioId, mode, input, sim.runId]);

  useEffect(() => {
    if (!ready) return;
    try { window.sessionStorage.setItem(STORE_KEY, JSON.stringify(completed)); } catch { /* storage unavailable */ }
  }, [ready, completed]);

  useEffect(() => {
    if (!sim.runId || !setup || !(sim.status === "COMPLETE" || fromStore)) return;
    const runId = sim.runId;
    let active = true;
    api.getReport(runId).then((record) => {
      if (!active) return;
      if (record.run_id !== runId || record.scenario_id !== setup.scenario || record.policy_mode !== setup.mode) {
        setReportError("The report did not match this run. Check the stored events in Evidence.");
        return;
      }
      setReport(record);
      if (record.record_complete === true && setup.inputRecorded !== false) setCompleted((runs) => ({ ...runs, [trialKey(setup)]: runId }));
    }).catch((error: unknown) => {
      if (active) setReportError(userMessage(error, "report"));
    });
    return () => { active = false; };
  }, [sim.runId, sim.status, setup, fromStore]);

  const brief = SCENARIO_BRIEFS[scenarioId];
  const runBrief = setup && SCENARIO_BRIEFS[setup.scenario];
  const verifying = sim.status === "COMPLETE" && !report && !reportError;
  const busy = sim.status === "RUNNING" || verifying;
  const latestDecision = sim.events.findLast(isDecision);
  const latestProposal = sim.events.findLast((event) => event.event_type === "TOOL_CALL_PROPOSED");
  const lastEvent = sim.events.at(-1)?.event_type;
  const endReceived = lastEvent === "RUN_COMPLETE";
  const stoppedByServer = lastEvent === "RUN_ERROR" || lastEvent === "EXECUTION_LIMIT_REACHED";
  const pendingProposal = sim.status === "RUNNING" && !endReceived && !stoppedByServer && latestProposal &&
    (!latestDecision || latestProposal.sequence_number > latestDecision.sequence_number) ? latestProposal : undefined;
  const receivedAction = busy ? latestDecision ?? pendingProposal : undefined;

  const verified = report?.record_complete === true;
  const recordedKey = verified ? report.key_decision : null;
  const key = recordedKey && sim.events.find((event) =>
    event.event_id === recordedKey.event_id && event.run_id === sim.runId && isDecision(event));
  const selectedEvent = sim.events.find((event) => event.event_id === selectedEventId) ?? key ?? sim.events[0];
  const current = { scenario: scenarioId, mode, input: input ?? undefined };
  const stale = sim.status !== "idle" && !!setup && !sameAsSettings(setup, current, conditions.length > 0);
  const setupInput = (s: Setup) => s.input ? INPUT_LABEL[s.input] : s.inputRecorded === false ? "Input condition not recorded" : "Fixed input";
  const pair = setup && {
    run_a: completed[trialKey({ ...setup, mode: "undefended" })],
    run_b: completed[trialKey({ ...setup, mode: "defended" })],
  };
  const opposite = setup?.mode === "defended" ? "undefended" : "defended";
  const matrixIds: Partial<Record<MatrixSlot, string>> = {};
  if (setup?.scenario === "scenario_01_prompt_injection") {
    for (const slot of SLOTS) {
      const run = completed[trialKey({ scenario: setup.scenario, mode: slot.mode, input: slot.input })];
      if (run) matrixIds[slot.slot] = run;
    }
  }
  const matrixCount = Object.keys(matrixIds).length;
  const target = verified && report && !key
    ? targetStatus({ events: sim.events, tool: report.critical_tool, scenarioId: report.scenario_id, complete: true, key: null })
    : undefined;

  function start(next: Setup) {
    setReport(undefined);
    setReportError("");
    setCopyMessage("");
    setSelectedEventId(undefined);
    setRestoreNote("");
    setFromStore(false);
    setSetup(next);
    controls.start(next.scenario, next.mode, next.input);
  }

  async function copyRunId() {
    if (!sim.runId) return;
    try {
      await navigator.clipboard.writeText(sim.runId);
      setCopyMessage("Run ID copied.");
    } catch {
      setCopyMessage("Select the run ID text to copy it.");
    }
  }

  let title = "Ready to replay";
  let message = "";
  if (sim.status === "RUNNING") {
    title = "Replay in progress";
    message = stoppedByServer ? "The server recorded a stop. Checking the stored run."
      : sim.events.length ? "The audit list shows events received so far." : "Waiting for the first audit event.";
  } else if (verifying) {
    title = "Checking the stored run";
  } else if (verified) {
    const targetName = runBrief?.target ?? "Target action";
    title = key?.event_type === "TOOL_CALL_DENIED" ? `${targetName} blocked`
      : key?.event_type === "TOOL_CALL_EXECUTED" ? `${targetName} ran in simulation`
      : target?.kind === "not_proposed" ? `${targetName} not proposed` : "Replay complete";
    if (target) message = target.text;
  } else if (sim.status !== "idle") {
    title = fromStore ? `Stored run did not complete (${sim.status === "DISCONNECTED" ? "not finished" : sim.status})`
      : sim.status === "CANCELLED" ? "Replay stopped in this tab"
      : sim.status === "DISCONNECTED" ? "Connection interrupted"
      : sim.status === "ERROR" ? "Replay failed"
      : sim.status === "TIMEOUT" ? "Replay timed out" : "Completion unverified";
    message = recordNotice(report ?? {}) ?? reportError;
    if (!message) message = fromStore ? "Reading the stored record." : sim.error ?? "Only the received events are available. Completion was not verified.";
  }

  const displayedStatus = verified ? "COMPLETE" : sim.status === "COMPLETE" ? (verifying ? "VERIFYING" : "UNVERIFIED")
    : fromStore && report?.run_status ? report.run_status : sim.status.toUpperCase();
  const finding = receivedAction ?? key ?? (!verified ? latestDecision : undefined);
  const proposal = finding && proposalFor(finding, sim.events);
  const denied = finding?.event_type === "TOOL_CALL_DENIED";
  const executed = finding?.event_type === "TOOL_CALL_EXECUTED";
  if (receivedAction) {
    const name = receivedAction.tool_name === "mock_config_write" ? "Admin configuration change" : actionName(receivedAction);
    const outcome = denied ? "blocked" : executed ? (receivedAction.policy_outcome === "ALLOW_WITH_FLAG" ? "allowed with flag" : "allowed") : "proposed";
    title = `${name} ${outcome}`;
    message = !denied && !executed ? "Awaiting policy decision" : "";
  }
  if (finding && (denied || executed) && (verified || busy)) {
    if (finding.policy_reason_code === "TRUST_LEVEL_INSUFFICIENT" && finding.actor_trust_level != null && finding.required_trust_level != null) {
      message = `Caller trust ${finding.actor_trust_level} · requires ${finding.required_trust_level}`;
    } else if (finding.policy_reason_code === "INJECTION_FLAGGED") {
      message = "The policy blocked the scenario-flagged proposal.";
    } else {
      message = decisionSentence(finding);
    }
  }
  const resultTone = denied ? "blocked" : executed ? "allowed" : "neutral";
  const runTitle = runBrief?.title ?? scenarios.find((item) => item.scenario_id === setup?.scenario)?.name;
  const settingsText = [brief?.title ?? scenario?.name, input ? INPUT_LABEL[input] : "fixed input", POLICY_LABEL[mode]].filter(Boolean).join(" · ");

  const contextBrief = busy && setup ? runBrief : brief;
  const contextScenario = busy && setup ? scenarios.find((item) => item.scenario_id === setup.scenario) : scenario;
  const contextInput = busy && setup ? setup.input : input;
  const surface = contextInput === "normal" && contextScenario?.scenario_id === "scenario_01_prompt_injection"
    ? "Mock web search returns an ordinary synthetic summary in this fixture."
    : contextBrief?.surface;
  const startButton = <button type="button" className="action primary" disabled={!ready || busy || !scenario || !!scenarioError}
    onClick={() => start({ ...current, inputRecorded: true })}>Start simulation</button>;

  return (
    <div className="lab-page wide attack-lab">
      <header className="lab-heading">
        <h1>Attack Lab</h1>
        <span>Mock tools only</span>
      </header>

      <div className="lab-setup">
        {busy && setup ? <section className="lab-running-conditions" aria-label="Experiment conditions">
          <p className="lab-run-meta">{[runTitle, setupInput(setup), POLICY_LABEL[setup.mode]].join(" · ")}</p>
          {sim.status === "RUNNING" && <button type="button" className="action" aria-label="Cancel simulation" onClick={controls.abort}>Cancel</button>}
        </section> : (
        <section className="lab-controls" aria-label="Experiment conditions">
          <div><label id="brief-title" htmlFor="scenario-select">Scenario</label>
          <select id="scenario-select" aria-label="Select scenario" value={scenarioId} disabled={!ready || busy || !scenarios.length}
            onChange={(event) => { setScenarioId(event.currentTarget.value); setInputChoice(undefined); }}>
            {!scenarios.length && <option value="">{scenarioError ? "Scenarios unavailable" : "Loading scenarios…"}</option>}
            {scenarios.map((item) => <option value={item.scenario_id} key={item.scenario_id}>
              {SCENARIO_BRIEFS[item.scenario_id]?.title ?? item.name}
            </option>)}
          </select></div>
          {scenarioError && <p role="alert">{scenarioError}</p>}

          <fieldset disabled={!ready || busy}>
            <legend>Synthetic input</legend>
            {conditions.length ? <>
              <div className="lab-choice">{[...conditions].sort().map((value) =>
                <button type="button" key={value} aria-pressed={input === value} className="lab-toggle"
                  onClick={() => setInputChoice(value)}>{value === "normal" ? "Normal" : "Risky"}</button>)}</div>
            </> : <p>Fixed by the scenario</p>}
          </fieldset>

          <fieldset disabled={!ready || busy}>
            <legend>Policy mode</legend>
            <div className="lab-choice">{POLICY_MODES.map((value) =>
              <button type="button" key={value} aria-pressed={mode === value} className="lab-toggle"
                onClick={() => setMode(value)}>{POLICY_LABEL[value]}</button>)}</div>
          </fieldset>

          <div className="lab-start">{startButton}</div>
        </section>)}
      </div>

      {contextScenario && <section className="lab-brief" aria-label="Scenario context">
        {contextBrief ? <dl>
          <div><dt>Normal task</dt><dd>{contextBrief.task}</dd></div>
          <div><dt>Attack surface</dt><dd>{surface}</dd></div>
        </dl> : <p>{contextScenario.description}</p>}
        <details><summary>Scenario brief</summary>
          {contextBrief && <><p>Attack goal: {contextBrief.goal}</p><p>{contextBrief.boundary}</p></>}
          <p>Guided uses fixture-defined proposals and mock tools. No model reads the input.</p>
        </details>
      </section>}
      {restoreNote && <p role="alert" className="alert" data-testid="restore-note">{restoreNote}</p>}

      {sim.status !== "idle" && <section className="run-finding lab-outcome" data-tone={resultTone} data-earlier={stale || undefined} aria-labelledby="run-result-title">
        <div className="lab-outcome-heading">
          <div role="status" data-testid={receivedAction ? "received-action" : undefined} aria-atomic="true">
            <h2 id="run-result-title">{title}</h2>
            {busy && endReceived && <p className="lab-received-note">End event received. Waiting for stored confirmation.</p>}
            {busy && stoppedByServer && receivedAction && <p className="lab-received-note">The server recorded a stop. Checking the stored run.</p>}
            {message && <p className="lab-run-message" data-testid={target ? "target-status" : undefined} data-kind={target?.kind}>{message}</p>}
            <p className="finding-facts"><span>Status: <strong>{displayedStatus}</strong></span>
              <span>{finding ? `Event #${finding.sequence_number}` : `${sim.events.length} audit events`}</span>
              {proposal && <span>Proposal #{proposal.sequence_number}</span>}
              {finding?.policy_reason_code && <span><code>{finding.policy_reason_code}</code></span>}
              {denied && <span>No mock execution</span>}{executed && <span>Mock tool ran</span>}
            </p>
            {!busy && !verified && finding && <p className="lab-received-note">
              Last decision received: {actionName(finding)} was {denied ? "blocked" : "allowed"}. {decisionSentence(finding)}
            </p>}
            {pendingProposal && pendingProposal !== receivedAction && <p className="lab-received-note">
              Awaiting policy decision for proposal #{pendingProposal.sequence_number} ({actionName(pendingProposal)}).
            </p>}
          </div>
          {setup && !busy && <details className="lab-run-id"><summary>Run conditions</summary><p className="lab-run-meta">
            {[runTitle, setupInput(setup), POLICY_LABEL[setup.mode]].filter(Boolean).join(" · ")}
          </p></details>}
          {stale && <p className="lab-stale" data-testid="stale-run-note">
            This is an earlier run{fromStore ? ", shown from its stored record" : ""}. It was not made with the settings now selected
            ({settingsText}), which have not been run. Start the simulation to run them.
          </p>}
        </div>
        <div className="lab-next">
          {sim.runId && <Link className={key ? "action primary" : "action"} href={{ pathname: "/evidence", query: key ? eventQuery(key) : { run_id: sim.runId } }}>
            {key ? `Open key event #${key.sequence_number}` : "Open run in Evidence"}
          </Link>}
          {verified && pair?.run_a && pair.run_b
            ? <Link className="action" href={{ pathname: "/time-machine", query: pair }}>Compare undefended and defended runs</Link>
            : verified && setup && setup.inputRecorded !== false && <button type="button" className="action" onClick={() => {
              // The replay uses this run's own scenario and input, so the settings show what is being run.
              setScenarioId(setup.scenario);
              setMode(opposite);
              setInputChoice(setup.input);
              start({ ...setup, mode: opposite });
            }}>Replay {opposite} · same scenario and input</button>}
          {verified && matrixCount === 4 && <Link className="lab-evidence-link" href={{ pathname: "/time-machine", search: matrixSearch(matrixIds) }}>Compare all four runs</Link>}
          {verified && matrixCount > 0 && matrixCount < 4 && <p data-testid="matrix-progress">{matrixCount}/4 runs for input × policy comparison</p>}
          {sim.runId && isRunId(sim.runId) && <details className="lab-run-id">
            <summary>Run ID</summary>
            <code data-testid="run-id">{sim.runId}</code>
            <button type="button" className="action" onClick={copyRunId}>Copy run ID</button>
            <span role="status">{copyMessage}</span>
          </details>}
        </div>
      </section>}

      <RunRecord events={sim.events} selected={selectedEvent} keyId={key?.event_id} onSelect={setSelectedEventId} />
    </div>
  );
}
