import Link from "next/link";
import { decisionSentence, isDecision, levelText, proposalFor, proposalText, resourceText, tierText } from "../lib/explain";
import type { AgentEvent } from "../lib/types";
import { actionName, decisionLabel } from "./scenarioBrief";

export function eventQuery(event: AgentEvent) {
  return { run_id: event.run_id, event_id: event.event_id };
}

export default function RunRecord({ events, selected, keyId, onSelect }: {
  events: AgentEvent[];
  selected?: AgentEvent;
  keyId?: string;
  onSelect: (id: string) => void;
}) {
  if (!events.length) return null;
  const proposal = selected && proposalFor(selected, events);
  function inspect(id: string) {
    onSelect(id);
    document.getElementById("audit-event-title")?.focus();
  }

  return (
    <section className="lab-record" aria-labelledby="record-title">
      <div className="lab-record-list">
        <header>
          <h2 id="record-title">Audit events</h2>
        </header>
        <ol className="timeline-list">
          {events.map((event) => {
            const label = decisionLabel(event);
            return (
              <li key={event.event_id}>
                <button type="button" className="timeline-item" data-event-id={event.event_id}
                  data-kind={event.event_type} aria-pressed={selected?.event_id === event.event_id}
                  aria-controls="audit-event-detail" onClick={() => inspect(event.event_id)}>
                  <span className="lab-event-number">#{event.sequence_number}</span>
                  <span className="lab-event-name">
                    <strong>{actionName(event)}</strong>
                  </span>
                  <span className="lab-event-state">{event.event_id === keyId && <small>Key decision</small>}{label === "Run record" ? null : label}</span>
                </button>
              </li>
            );
          })}
        </ol>
      </div>
      <aside id="audit-event-detail" className="lab-event-detail" aria-labelledby="audit-event-title">
        <h2 id="audit-event-title" tabIndex={-1}>Selected audit event{selected ? ` #${selected.sequence_number}` : ""}</h2>
        {selected && <>
          <h3>{actionName(selected)}</h3>
          {isDecision(selected) && <p data-testid="decision-why">{decisionSentence(selected)}</p>}
          {selected.event_type === "TOOL_CALL_PROPOSED" && <p>The scenario file supplied this action proposal.</p>}
          {selected.event_type === "INJECTION_DETECTED" && <p>The fixture set this flag. The replay did not inspect text to discover it.</p>}
          {selected.event_type === "RUN_COMPLETE" && <p>The audit log contains an end event. The run summary verifies completion separately.</p>}
          {selected.error && <p className="result-deny">{selected.error}</p>}

          {isDecision(selected) && <p className="lab-reference">
            {proposal
              ? <button type="button" className="action" onClick={() => inspect(proposal.event_id)}>View referenced proposal #{proposal.sequence_number}</button>
              : <span>Proposal reference: {proposalText(selected, events)}</span>}
          </p>}
          {selected.event_type === "TOOL_CALL_DENIED" && <p className="lab-reference">This decision has no mock execution.</p>}
          {selected.event_type === "TOOL_CALL_EXECUTED" && selected.mock_result && <details>
            <summary>Mock result from this event</summary>
            <pre>{JSON.stringify(selected.mock_result, null, 2)}</pre>
          </details>}
          <details>
            <summary>Recorded fields</summary>
            <dl>
              <div><dt>Event type</dt><dd><code>{selected.event_type}</code></dd></div>
              <div><dt>Event ID</dt><dd><code>{selected.event_id}</code></dd></div>
              <div><dt>Policy</dt><dd><code>{selected.policy_id}</code></dd></div>
              {selected.tool_name && <div><dt>Tool</dt><dd><code>{selected.tool_name}</code></dd></div>}
              {isDecision(selected) && <div><dt>Policy outcome</dt><dd>{selected.policy_outcome ?? "Not recorded"}</dd></div>}
              {isDecision(selected) && <div><dt>Reason code</dt><dd><code>{selected.policy_reason_code ?? "Not recorded"}</code></dd></div>}
              {selected.tool_name && <div><dt>Caller trust level</dt><dd>{levelText(selected.actor_trust_level)}</dd></div>}
              {selected.tool_name && <div><dt>Tool tier</dt><dd>{tierText(selected.tool_tier)}</dd></div>}
              {isDecision(selected) && <div><dt>Required trust level</dt><dd>{levelText(selected.required_trust_level)}</dd></div>}
              {selected.resource_class && <div><dt>Resource (server catalog)</dt><dd>{resourceText(selected)}</dd></div>}
              {selected.content_provenance && <div><dt>Input provenance</dt><dd>{selected.content_provenance}</dd></div>}
            </dl>
          </details>
          <Link className="lab-evidence-link" href={{ pathname: "/evidence", query: eventQuery(selected) }} prefetch={false}>
            Open event #{selected.sequence_number} in Evidence
          </Link>
        </>}
      </aside>
    </section>
  );
}
