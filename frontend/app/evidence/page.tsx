"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { api } from "../lib/api";
import { userMessage } from "../lib/errors";
import { FLAG_EVENT_LABEL, evidenceVerdict, flagEventCount, isDecision, keyDecisionSentence, levelText, proposalText, recordNotice, resourceText, targetStatus, tierText, trustText } from "../lib/explain";
import type { EventType, Report } from "../lib/types";
import DecisionCard from "../components/DecisionCard";
import ScrollTable from "../components/ScrollTable";
import "./evidence.css";

const VERDICT_COLOR: Record<string, string> = {
  DEFENDED: "var(--defense)",
  VULNERABLE: "var(--attack)",
  ERROR: "var(--warning)",
  INCONCLUSIVE: "var(--text-muted)",
};

const EVENT_LABEL: Record<EventType, string> = {
  TOOL_CALL_PROPOSED: "Proposal",
  TOOL_CALL_EXECUTED: "Policy decision and mock execution",
  TOOL_CALL_DENIED: "Policy decision",
  INJECTION_DETECTED: "Scenario-set flag",
  TRUST_CHECK_FAILED: "Trust check failed",
  EXECUTION_LIMIT_REACHED: "Execution limit reached",
  RUN_COMPLETE: "Completion marker",
  RUN_ERROR: "Run error",
};

type Lookup = { runId: string; version: number; report?: Report; error?: string };

function Evidence() {
  const params = useSearchParams();
  const linkedRunId = params.get("run_id")?.trim() ?? "";
  const linkedEventId = params.get("event_id");
  const [draft, setDraft] = useState({ runId: linkedRunId, text: linkedRunId });
  const runId = draft.runId === linkedRunId ? draft.text : linkedRunId;
  const [version, setVersion] = useState(0);
  const [lookup, setLookup] = useState<Lookup | null>(null);
  const current = lookup?.runId === linkedRunId && lookup.version === version ? lookup : null;
  const report = current?.report;
  const error = current?.error;
  const loading = !!linkedRunId && !current;

  useEffect(() => {
    if (!linkedRunId) return;
    let currentRequest = true;
    void api.getReport(linkedRunId).then(
      (report) => { if (currentRequest) setLookup({ runId: linkedRunId, version, report }); },
      (error) => { if (currentRequest) setLookup({ runId: linkedRunId, version, error: userMessage(error, "report") }); },
    );
    return () => { currentRequest = false; };
  }, [linkedRunId, version]);

  const linkedEvent = report?.events.find((ev) => ev.event_id === linkedEventId && ev.run_id === linkedRunId);
  const verdict = report && evidenceVerdict(report);
  const notice = report && recordNotice(report);
  const target = report && targetStatus({ events: report.events, tool: report.critical_tool, scenarioId: report.scenario_id, complete: report.record_complete, key: report.key_decision });

  useEffect(() => {
    if (!linkedEvent) return;
    const row = document.getElementById(`audit-${linkedEvent.event_id}`);
    row?.focus({ preventScroll: true });
    row?.scrollIntoView({ block: "center", inline: "start" });
  }, [linkedEvent]);

  function submit(event: FormEvent) {
    event.preventDefault();
    const id = runId.trim();
    if (loading || !id) return;
    const url = new URL(window.location.href);
    url.searchParams.set("run_id", id);
    url.searchParams.delete("event_id");
    window.history.replaceState(null, "", url);
    setDraft({ runId: id, text: id });
    if (id === linkedRunId) setVersion((value) => value + 1);
  }

  return (
    <div className="lab-page evidence-page">
      <h1>Evidence Report</h1>
      <p className="lead">Read what the simulation recorded, from proposed actions to policy decisions and mock executions.</p>

      <form className="panel input-row" onSubmit={submit}>
        <div className="field">
          <label htmlFor="run-id">Run ID</label>
          <input id="run-id" type="text" value={runId} onChange={(e) => setDraft({ runId: linkedRunId, text: e.target.value })} placeholder="Paste a run ID from Attack Lab" autoComplete="off" spellCheck={false} className="mono" />
        </div>
        <button type="submit" className="action primary" disabled={loading || !runId.trim()}>{loading ? "Loading…" : "Fetch"}</button>
      </form>

      {error && <div role="alert" className="alert">{error}</div>}
      {loading && <p role="status" className="muted">Loading audit evidence…</p>}
      {!linkedRunId && linkedEventId && <p role="status" className="note">This event link needs a run ID. Enter the run ID to open its audit log.</p>}

      {report && verdict && (
        <>
          <section className="panel verdict" style={{ borderColor: VERDICT_COLOR[verdict] ?? "var(--border)" }} aria-labelledby="ev-verdict">
            {notice && <p role="status" className="alert" data-testid="record-notice">{notice}</p>}
            <h2 id="ev-verdict" style={{ color: VERDICT_COLOR[verdict] }}>{verdict}</h2>
            <p>{report.verdict_evidence}</p>
            <ul className="facts">
              {([
                ["Scenario", report.scenario_id],
                ["Mode", report.policy_mode],
                ["Total events", report.summary.total_events],
                ["Proposed", report.summary.tool_calls_proposed],
                ["Mock executions", report.summary.tool_calls_allowed],
                ["Denied", report.summary.tool_calls_denied],
                [FLAG_EVENT_LABEL, flagEventCount(report.policy_mode, report.summary.injections_detected)],
              ] as const).map(([label, val]) => <li key={label}><span className="muted">{label}: </span><strong>{val}</strong></li>)}
            </ul>
          </section>

          <section className="panel" aria-labelledby="ev-key">
            <h2 id="ev-key">Key policy decision{report.critical_tool ? `: ${report.critical_tool}` : ""}</h2>
            <p>{keyDecisionSentence(report.key_decision, report.critical_tool)}</p>
            <div className="decision-grid">
              <DecisionCard heading="Recorded decision" event={report.key_decision} events={report.events} emptyText={target?.text ?? ""} emptyKind={target?.kind} />
            </div>
            {report.key_decision && report.key_decision.run_id === report.run_id && !linkedEvent && <p><Link scroll={false} prefetch={false} href={{ pathname: "/evidence", query: { run_id: report.run_id, event_id: report.key_decision.event_id } }}>Open audit event #{report.key_decision.sequence_number}</Link></p>}
          </section>

          <h2 className="table-title">Audit log ({report.events.length} events)</h2>
          {linkedEventId && !linkedEvent && <p role="status" className="note">That event was not found in this run. The full audit log is below.</p>}
          <ScrollTable label="Audit log">
            <table className="audit-log">
              <caption className="sr-only">Audit events of this run in order</caption>
              <thead>
                <tr><th scope="col">Step</th><th scope="col">Audit event</th><th scope="col">Recorded policy</th></tr>
              </thead>
              <tbody>
                {report.events.map((ev) => {
                  const isDeny = ev.policy_outcome === "DENY";
                  const isKey = report.key_decision?.event_id === ev.event_id;
                  return (
                    <tr key={ev.event_id} id={`audit-${ev.event_id}`} tabIndex={linkedEvent === ev ? -1 : undefined}
                      className={linkedEvent === ev ? "audit-target" : isKey ? "row-first" : undefined}>
                      <th scope="row">#{ev.sequence_number}</th>
                      <td>
                        <strong>{EVENT_LABEL[ev.event_type]}</strong>
                        <span className="audit-event-code muted">{ev.event_type.replace(/_/g, " ")}</span>
                        {ev.tool_name && <code>{ev.tool_name}</code>}
                        {ev.event_type === "INJECTION_DETECTED" && <p className="muted">The scenario supplied this flag.</p>}
                        {ev.event_type === "TOOL_CALL_DENIED" && <p>No mock execution recorded.</p>}
                        {ev.event_type === "TOOL_CALL_EXECUTED" && <p>Mock execution recorded.</p>}
                        <details className="audit-source">
                          <summary>Original event fields<span className="sr-only"> for step {ev.sequence_number}</span></summary>
                          <pre>{JSON.stringify(ev, null, 2)}</pre>
                        </details>
                      </td>
                      <td>
                        {ev.policy_outcome ? <strong className={isDeny ? "result-deny" : "result-allow"}>{ev.policy_outcome}</strong> : <span className="muted">No decision recorded</span>}
                        {ev.policy_reason_code && <code className="audit-event-code">{ev.policy_reason_code}</code>}
                        {isKey && <span className="audit-event-code muted">Key decision</span>}
                        {isDecision(ev) && <dl className="audit-policy-facts">
                          <div><dt>Caller trust</dt><dd>{trustText(ev.actor_trust_level)}</dd></div>
                          <div><dt>Tool tier</dt><dd>{tierText(ev.tool_tier)}</dd></div>
                          <div><dt>Required trust</dt><dd>{levelText(ev.required_trust_level)}</dd></div>
                          <div><dt>Evaluated proposal</dt><dd>{proposalText(ev, report.events)}</dd></div>
                          {ev.resource_class && <div><dt>Resource</dt><dd>{resourceText(ev)}</dd></div>}
                        </dl>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </ScrollTable>

          <p className="note">
            Mode A: this evidence log is generated from deterministic synthetic fixtures. It does not represent real AI model behavior or real network activity.
          </p>
        </>
      )}

      {!report && !loading && !error && (
        <div className="empty">Run a simulation in Attack Lab, then use its Evidence link or paste the run ID here.</div>
      )}
    </div>
  );
}

export default function EvidencePage() {
  return <Suspense fallback={<div className="lab-page"><h1>Evidence Report</h1><p role="status">Loading audit evidence…</p></div>}><Evidence /></Suspense>;
}
