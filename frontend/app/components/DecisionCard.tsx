import type { AgentEvent } from "../lib/types";
import { POLICY_TEXT, decisionFacts } from "../lib/explain";

/** One tool-call decision, shown from its audit event. Missing values say "not recorded". `events` (same run) lets the card name the evaluated proposal. */
export default function DecisionCard({ heading, event, emptyText, emptyKind, showPolicyDescription = true, events }: { heading: string; event: AgentEvent | null | undefined; emptyText: string; emptyKind?: string; showPolicyDescription?: boolean; events?: readonly AgentEvent[] }) {
  if (!event) {
    return <div className="decision-card" data-testid={emptyKind ? "target-status" : undefined} data-kind={emptyKind}><h3>{heading}</h3><p>{emptyText}</p></div>;
  }
  const facts = decisionFacts(event, events);
  const denied = event.event_type === "TOOL_CALL_DENIED";
  return <div className="decision-card" data-testid="decision-card">
    <h3>{heading}</h3>
    <p className={denied ? "result-deny" : "result-allow"}><strong>{facts.result}</strong></p>

    <p>{facts.why}</p>
    <details><summary>Audit fields</summary>
    <dl>{facts.rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    </details>
    {showPolicyDescription && <p className="muted">{POLICY_TEXT[event.policy_id] ?? `Policy ${event.policy_id}`}</p>}
  </div>;
}
