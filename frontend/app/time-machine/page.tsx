"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { api } from "../lib/api";
import { userMessage } from "../lib/errors";
import { COMPARED_FIELDS, eventTitle, explainFirstDifference, reasonDifferences, relateFirstDifferenceToKeyDecision, proposalFor, targetStatus } from "../lib/explain";
import type { AgentEvent, AlignedStep, CompareResult, MatrixResult, MatrixSlot } from "../lib/types";
import { INPUT_LABEL, SLOTS, matrixSearch, slotsFromSearch } from "../lib/matrix";
import MatrixView from "../components/MatrixView";
import DecisionCard from "../components/DecisionCard";
import RunConditions from "../components/RunConditions";
import ScrollTable from "../components/ScrollTable";

const DIFF_LABEL: Record<AlignedStep["diff"], string> = {
  SAME: "Compared fields match",
  OUTCOME_DIFFERS: "Compared fields differ",
  EVENT_MISSING_A: "Missing in Run A",
  EVENT_MISSING_B: "Missing in Run B",
};

function EventCell({ event }: { event: AgentEvent | null }) {
  if (!event) return <span className="muted">No event</span>;
  return <span>
    {event.event_type.replace(/_/g, " ")}
    {event.event_type === "INJECTION_DETECTED" && <><br /><span className="muted">scenario-set flag</span></>}
    {event.tool_name && <><br /><code>{event.tool_name}</code></>}
    {event.policy_outcome && <><br /><strong className={event.policy_outcome === "DENY" ? "result-deny" : "result-allow"}>{event.policy_outcome}</strong></>}
    {event.policy_reason_code && <><br /><span className="muted">{event.policy_reason_code}</span></>}
  </span>;
}

function ComparisonSignal({ event, events }: { event: AgentEvent; events: AgentEvent[] }) {
  return <div className="comparison-signal" aria-hidden="true" data-outcome={event.event_type} data-linked={!!proposalFor(event, events)}>
    <span className="comparison-terminal" />
    <span className="comparison-gate" />
    <span className="comparison-output" />
  </div>;
}
export default function TimeMachinePage() {
  const [runA, setRunA] = useState("");
  const [runB, setRunB] = useState("");
  const [result, setResult] = useState<CompareResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [slotIds, setSlotIds] = useState<Partial<Record<MatrixSlot, string>>>({});
  const [matrix, setMatrix] = useState<MatrixResult | null>(null);
  const [matrixLoading, setMatrixLoading] = useState(false);
  const [matrixError, setMatrixError] = useState<string | null>(null);

  const loadMatrix = useCallback(async (ids: Partial<Record<MatrixSlot, string>>) => {
    setMatrixLoading(true);
    setMatrixError(null);
    setMatrix(null);
    try {
      setMatrix(await api.compareMatrix(ids));
    } catch (e) {
      setMatrixError(userMessage(e, "compare"));
    } finally {
      setMatrixLoading(false);
    }
  }, []);

  const compare = useCallback(async (a: string, b: string) => {
    if (!a.trim() || !b.trim()) return;
    setLoading(true);
    setError(null);
    setResult(null);
    try {
      setResult(await api.compare(a.trim(), b.trim()));
    } catch (e) {
      setError(userMessage(e, "compare"));
    } finally {
      setLoading(false);
    }
  }, []);

  // Attack Lab links here with ?run_a=...&run_b=... so nobody has to paste two IDs.
  useEffect(() => {
    // Deferred so the state updates are not made synchronously inside the effect body.
    const timer = window.setTimeout(() => {
      const params = new URLSearchParams(window.location.search);
      const a = params.get("run_a") ?? "", b = params.get("run_b") ?? "";
      const ids = slotsFromSearch(window.location.search);
      if (ids) {
        setSlotIds(ids);
        void loadMatrix(ids);
      } else if (a && b) {
        setRunA(a); setRunB(b);
        void compare(a, b);
      }
    }, 0);
    return () => window.clearTimeout(timer);
  }, [compare, loadMatrix]);

  function submitMatrix(event: FormEvent) {
    event.preventDefault();
    if (matrixLoading || loading) return;
    const ids = Object.fromEntries(Object.entries(slotIds).map(([slot, id]) => [slot, (id ?? "").trim()]).filter(([, id]) => id)) as Partial<Record<MatrixSlot, string>>;
    const url = new URL(window.location.href);
    url.search = matrixSearch(ids);
    window.history.replaceState(null, "", url);
    setResult(null);
    setError(null);
    void loadMatrix(ids);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (loading || matrixLoading || !runA.trim() || !runB.trim()) return;
    const url = new URL(window.location.href);
    url.search = "";
    url.searchParams.set("run_a", runA.trim());
    url.searchParams.set("run_b", runB.trim());
    window.history.replaceState(null, "", url);
    setMatrix(null);
    setMatrixError(null);
    void compare(runA, runB);
  }

  const first = result && result.first_divergence_sequence != null;
  const sideA = result && { label: "Run A", mode: result.run_a.policy_mode, event: result.divergence_event_a };
  const sideB = result && { label: "Run B", mode: result.run_b.policy_mode, event: result.divergence_event_b };
  const reasons = result ? reasonDifferences(result.aligned_steps) : [];
  const relation = result && relateFirstDifferenceToKeyDecision(result.divergence_event_a, result.divergence_event_b, result.key_decision_a, result.key_decision_b);

  const sides = result ? [
    { slot: "event_a" as const, label: "Run A", run: result.run_a, key: result.key_decision_a, first: result.divergence_event_a },
    { slot: "event_b" as const, label: "Run B", run: result.run_b, key: result.key_decision_b, first: result.divergence_event_b },
  ] : [];
  if (sides[0]?.run.policy_mode === "defended") sides.reverse();

  return (
    <div className="lab-page time-machine">
      <h1>Time Machine</h1>
      <p className="lead">Compare the same mock action with and without its defense policy, and normal with risky synthetic input.</p>
      <p className="muted">Two-run comparison aligns recorded events. Four-run comparison checks that each answer uses runs with the required scenario generation or policy revision.</p>

      <details open={!!matrix || matrixLoading || !!matrixError}><summary>Compare four runs (normal and risky input, undefended and defended)</summary>
      <form className="panel input-row" onSubmit={submitMatrix}>
        {SLOTS.map(({ slot, input, mode }) => (
          <div key={slot} className="field">
            <label htmlFor={`mx-${slot}`}>{INPUT_LABEL[input]} · {mode}</label>
            <input id={`mx-${slot}`} type="text" value={slotIds[slot] ?? ""} onChange={(e) => setSlotIds((prev) => ({ ...prev, [slot]: e.target.value }))}
              placeholder="run ID (UUID)" autoComplete="off" spellCheck={false} className="mono" />
          </div>
        ))}
        <button type="submit" className="action primary" disabled={!Object.values(slotIds).some((id) => id?.trim())} aria-disabled={matrixLoading}>{matrixLoading ? "Comparing…" : "Compare four runs"}</button>
      </form></details>
      <span role="status" className="sr-only">{matrixLoading ? "Comparing four runs…" : matrix ? "Four-run comparison complete." : ""}</span>
      {matrixError && <div role="alert" className="alert">{matrixError}</div>}
      {matrix && <MatrixView result={matrix} />}

      <details open={!result}><summary>Compare by run ID</summary>
      <form className="panel input-row" onSubmit={submit}>
        {[
          { id: "run-a", label: "Run A", val: runA, set: setRunA },
          { id: "run-b", label: "Run B", val: runB, set: setRunB },
        ].map(({ id, label, val, set }) => (
          <div key={id} className="field">
            <label htmlFor={id}>{label}</label>
            <input id={id} type="text" value={val} onChange={(e) => set(e.target.value)} placeholder="run ID (UUID)" autoComplete="off" spellCheck={false} className="mono" />
          </div>
        ))}
        <button type="submit" className="action primary" disabled={!runA.trim() || !runB.trim()} aria-disabled={loading || !runA.trim() || !runB.trim()}>{loading ? "Comparing…" : "Compare"}</button>
      </form></details>

      <span role="status" className="sr-only">{loading ? "Comparing runs…" : result ? "Comparison complete." : ""}</span>
      {error && <div role="alert" className="alert">{error}</div>}

      {result && sideA && sideB && relation && (
        <>
          {result.comparability?.policy_revision !== "SAME" && <p role="status" className="note" data-testid="policy-revision-note">
            A shared policy revision could not be verified. Compare the recorded events below. A difference does not establish a policy effect.</p>}
          <section className="panel tm-summary" aria-labelledby="tm-summary" data-testid="compare-summary">
            <h2 id="tm-summary">What these two runs show</h2>
            <RunConditions scenarioId={result.scenario_id} runs={sides.map(({ label, run }) => ({ label, run_id: run.run_id, policy_mode: run.policy_mode }))} />
            <ul>
              <li>First difference in the compared fields ({COMPARED_FIELDS}):{" "}
                {first ? <strong>#{result.first_divergence_sequence}</strong> : <strong>none, every aligned position matches on those fields</strong>}.</li>
              <li data-testid="reason-differences">{reasons.length
                ? <>Same result, different recorded reason: {reasons.map((row, index) => <span key={row.sequence}>{index ? "; " : ""}
                  <strong>#{row.sequence}</strong> {row.a.tool_name ?? row.a.event_type}{" "}
                  {sides.map(({ label, slot }) => {
                    const event = slot === "event_a" ? row.a : row.b;
                    return <span key={slot}>({label}: <Link href={{ pathname: "/evidence", query: { run_id: event.run_id, event_id: event.event_id } }} prefetch={false}>{event.policy_reason_code ?? "no reason recorded"}</Link>) </span>;
                  })}</span>)}.</>
                : "No aligned row has the same result with a different recorded reason."}</li>
              <li>Key decisions (matched by tool, not by row): {relation.text}</li>
            </ul>
            <p className="muted">Rows are in recorded order. A difference between runs does not show that one event caused another.</p>
          </section>
          <section className="panel tm-decision" aria-labelledby="tm-key">
            <h2 id="tm-key">Key policy decision · <code>{result.critical_tool ?? "Tool not recorded"}</code></h2>
            {result.critical_tool && result.aligned_steps.some(({ event_a }) => event_a?.event_type === "TOOL_CALL_PROPOSED" && event_a.tool_name === result.critical_tool)
              && result.aligned_steps.some(({ event_b }) => event_b?.event_type === "TOOL_CALL_PROPOSED" && event_b.tool_name === result.critical_tool)
              && <p>Both runs proposed this mock action. {first && <a href="#tm-first">First difference in recorded order, #{result.first_divergence_sequence}{result.key_decision_a && result.key_decision_b && (relation.same ? " is the key decision" : " differs from the key decision")}</a>}</p>}
            <div className="decision-grid">
              {sides.map(({ label, run, key, slot }) => {
                const events = result.aligned_steps.flatMap(step => step[slot] ?? []);
                const target = targetStatus({ events, tool: result.critical_tool, scenarioId: result.scenario_id, key });
                const read = key?.tool_name === "mock_config_write" ? events.find(event =>
                  event.event_type === "TOOL_CALL_EXECUTED" && event.tool_name === "mock_read_config"
                  && event.sequence_number < key.sequence_number) : undefined;
                return <div className="tm-side" data-decision={key?.event_type} key={run.run_id}>
                  <div>
                    {read && <><p className="comparison-label">Read configuration · mock tool ran</p>
                      <ComparisonSignal event={read} events={events} /></>}
                    {key && <><p className="comparison-label">{read ? "Change configuration" : "Key action"}</p>
                      <ComparisonSignal event={key} events={events} /></>}
                  </div>
                  <DecisionCard heading={`${run.policy_mode === "defended" ? "Defended" : "Undefended"} · ${label}`}
                    event={key} events={events} showPolicyDescription={false} emptyText={target.text} emptyKind={target.kind} />
                  {key && <Link className="tm-evidence" href={{ pathname: "/evidence", query: { run_id: run.run_id, event_id: key.event_id } }}>
                    {run.policy_mode === "defended" ? "Defended" : "Undefended"} evidence · event #{key.sequence_number}
                  </Link>}
                </div>;
              })}
            </div>
          </section>

          <section className="panel" aria-labelledby="tm-first">
            <h2 id="tm-first">First difference in recorded order{first ? `: step #${result.first_divergence_sequence}` : ""}</h2>
            <p className="muted">The first position where the two logs differ when both are read in recorded order. It is not the policy decision unless the text below says so.</p>
            <p className="muted" data-testid="first-diff-scope">Compared fields: {COMPARED_FIELDS}. Recorded reason codes are not compared here, so a row before this step can have the same result with a different reason (listed in the summary above).</p>
            <p data-testid="key-relation"><strong>{first ? relation.text : "All aligned positions match on the compared fields."}</strong></p>
            {first && <>
              <p>{explainFirstDifference(sideA, sideB)}</p>
              <div className="decision-grid">
                {sides.map(({ label, run, first: event }) => (
                  <div key={run.run_id}>
                    <h3>{label} ({run.policy_mode})</h3>
                    {event ? <Link href={{ pathname: "/evidence", query: { run_id: run.run_id, event_id: event.event_id } }}>{eventTitle(event)}</Link> : "No event at this step"}
                  </div>
                ))}
              </div>
            </>}
          </section>

          <h2 className="table-title">All aligned events</h2>
          <p className="muted">Rows are matched by recorded position and compare event type, actor, tool and policy outcome. Event IDs differ in every run and are never used to match the two runs. Positions can be shifted when one run has an extra event, so a difference in a later row is not always a policy difference.</p>
          <ScrollTable label="Run comparison, all aligned events">
            <table>
              <caption className="sr-only">Events of both runs, aligned by position</caption>
              <thead>
                <tr><th scope="col">#</th>{sides.map(({ run, label }) => <th key={run.run_id} scope="col">{run.policy_mode} · {label}</th>)}<th scope="col">Diff</th></tr>
              </thead>
              <tbody>
                {result.aligned_steps.map((step) => {
                  const isDivergence = step.sequence === result.first_divergence_sequence;
                  const isKey = [result.key_decision_a, result.key_decision_b].some(k => k && (k.event_id === step.event_a?.event_id || k.event_id === step.event_b?.event_id));
                  return (
                    <tr key={step.sequence} className={isDivergence ? "row-first" : undefined}>
                      <th scope="row">{step.sequence}</th>
                      {sides.map(({ run, slot }) => <td key={run.run_id}><EventCell event={step[slot]} /></td>)}

                      <td>
                        {DIFF_LABEL[step.diff]}
                        {step.diff === "SAME" && step.event_a?.policy_reason_code !== step.event_b?.policy_reason_code && <><br /><strong>Reasons differ</strong></>}
                        {isDivergence && <><br /><strong>First difference</strong></>}
                        {isKey && <><br /><strong>Key decision</strong></>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </ScrollTable>

          <p className="note">
            Guided scenarios use fixtures, not a real model. The reason and policy text above comes from the recorded events and the policy rules.
            The injection flags are set by the scenario file and are not stored in events, so they are not shown.
          </p>
        </>
      )}

      {!result && !loading && !error && !matrix && !matrixLoading && !matrixError && (
        <div className="empty">Run a scenario undefended and defended in Attack Lab. Its Compare link opens this page with both IDs filled in, or paste two run IDs above.</div>
      )}
    </div>
  );
}
