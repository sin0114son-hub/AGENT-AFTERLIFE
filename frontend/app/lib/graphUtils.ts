import type { Edge, Node } from "@xyflow/react";
import type { AgentEvent, EventType } from "./types";
import { isDecision, levelText, proposalFor } from "./explain.ts";

export const EVENT_LABEL: Record<EventType, string> = {
  TOOL_CALL_PROPOSED: "Action proposed",
  TOOL_CALL_EXECUTED: "Allowed, mock tool executed",
  TOOL_CALL_DENIED: "Denied at policy boundary",
  INJECTION_DETECTED: "Scenario-set injection flag",
  TRUST_CHECK_FAILED: "Trust check failed",
  EXECUTION_LIMIT_REACHED: "Execution limit reached",
  RUN_COMPLETE: "Run complete",
  RUN_ERROR: "Run error",
};

export type Zone = "header" | "rowlabel" | "proposal" | "policy" | "result" | "other";

export type AuditNode = Node<{
  label: string;
  /** Extra text lines under the label, read from the event. */
  lines?: string[];
  zone: Zone;
  event?: AgentEvent;
  /** The result node of an executed decision: the same record as the decision event. */
  execution?: boolean;
}, "audit">;

export const ZONES = {
  proposal: { name: "Action proposed", x: 55, width: 216 },
  policy: { name: "Policy boundary", x: 348, width: 216 },
  result: { name: "Mock result", x: 660, width: 192 },
} as const;
export const GRAPH_WIDTH = 852;
export const HEADER_H = 26, LABEL_H = 18, NODE_H = 92, ROW_PITCH = 116, ROW0_Y = 71, BAND_NODE_H = 40, BAND_PITCH = 48;


type Row = { proposal?: AgentEvent; decision?: AgentEvent };

/** Lines of the policy node. Only stored fields. A missing required trust level reads "Not recorded". */
function policyLines(e: AgentEvent): string[] {
  const need = e.required_trust_level, caller = e.actor_trust_level;
  const needLine = need === null || need === undefined ? (e.policy_reason_code === "UNDEFENDED_POLICY_NO_CHECK" ? "Trust check skipped" : "Required trust level: Not recorded")
    : caller === null || caller === undefined ? `Needs ${levelText(need)}`
    : `Needs ${need} · caller ${caller} ${caller >= need ? "meets it" : "is below"}`;
  const reason = e.policy_reason_code === "UNDEFENDED_POLICY_NO_CHECK" ? "Policy checks skipped" : e.policy_reason_code;
  return [reason ?? "Reason not recorded", needLine];
}

export function buildGraph(events: readonly AgentEvent[], running = false): { nodes: AuditNode[]; edges: Edge[]; height: number } {
  const sorted = [...events].sort((a, b) => a.sequence_number - b.sequence_number);

  // Group by stored references only. Order alone never joins a decision to a proposal.
  const rows: Row[] = [];
  const rowOf = new Map<string, Row>();
  const other: AgentEvent[] = [];
  for (const event of sorted) {
    if (event.event_type === "TOOL_CALL_PROPOSED") {
      const row: Row = { proposal: event };
      rows.push(row);
      rowOf.set(event.event_id, row);
    } else if (isDecision(event)) {
      const proposal = proposalFor(event, sorted);
      const row = proposal ? rowOf.get(proposal.event_id) : undefined;
      if (row && !row.decision) row.decision = event;
      else rows.push({ decision: event });
    } else {
      other.push(event);
    }
  }

  const nodes: AuditNode[] = [];
  const edges: Edge[] = [];
  const zoneOrder = ["proposal", "policy", "result"] as const;
  for (const zone of zoneOrder) {
    nodes.push({ id: `zone-${zone}`, type: "audit", position: { x: ZONES[zone].x, y: 0 }, width: ZONES[zone].width, height: HEADER_H,
      data: { label: ZONES[zone].name, zone: "header" } });
  }

  rows.forEach(({ proposal, decision }, index) => {
    const y = ROW0_Y + index * ROW_PITCH;
    if (proposal) {
      nodes.push({ id: `event-${proposal.event_id}`, type: "audit", position: { x: ZONES.proposal.x, y }, width: ZONES.proposal.width, height: NODE_H,
        data: { label: `#${proposal.sequence_number} ${proposal.tool_name ?? "Unknown tool"}`,
          lines: [`Source: ${proposal.content_provenance ?? "Not recorded"}`, ...(!decision ? [running ? "Awaiting linked decision" : "No linked decision recorded"] : [])],
          zone: "proposal", event: proposal } });

    }
    if (decision) {
      nodes.push({ id: `event-${decision.event_id}`, type: "audit", position: { x: ZONES.policy.x, y: y + (index % 2 ? 16 : -16) }, width: ZONES.policy.width, height: NODE_H,
        data: { label: `#${decision.sequence_number} ${decision.policy_outcome ?? decision.event_type}${!proposal && decision.tool_name ? ` · ${decision.tool_name}` : ""}`, lines: [...policyLines(decision), ...(!proposal ? [decision.proposal_event_id ? "Proposal reference unmatched" : "Proposal link not recorded"] : [])], zone: "policy", event: decision } });
      if (proposal) {
        // Drawn only because the decision stores proposal_event_id of this proposal (validated by proposalFor).
        edges.push({ id: `ref-${decision.event_id}`, source: `event-${proposal.event_id}`, target: `event-${decision.event_id}`, type: "default",
          className: "ref-edge", selectable: false,
          ariaLabel: `Decision #${decision.sequence_number} stores a reference to proposal #${proposal.sequence_number}` });
      }
      if (decision.event_type === "TOOL_CALL_EXECUTED") {
        nodes.push({ id: `execution-${decision.event_id}`, type: "audit", position: { x: ZONES.result.x, y }, width: ZONES.result.width, height: NODE_H,
          data: { label: `#${decision.sequence_number} Mock tool executed`, lines: [], zone: "result", event: decision, execution: true } });
        edges.push({ id: `execution-${decision.event_id}`, source: `event-${decision.event_id}`, target: `execution-${decision.event_id}`, type: "default",
          className: "execution-edge", selectable: false, ariaLabel: `Decision #${decision.sequence_number} is the mock execution record` });
      }
    }
  });

  let height = ROW0_Y + rows.length * ROW_PITCH;
  if (other.length) {
    nodes.push({ id: "other-label", type: "audit", position: { x: 0, y: height }, width: GRAPH_WIDTH, height: LABEL_H,
      data: { label: "Other recorded events · order only, no lines", zone: "rowlabel" } });
    other.forEach((event, index) => {
      const column = zoneOrder[index % zoneOrder.length], line = Math.floor(index / zoneOrder.length);
      nodes.push({ id: `event-${event.event_id}`, type: "audit", position: { x: ZONES[column].x, y: height + LABEL_H + 4 + line * BAND_PITCH },
        width: ZONES[column].width, height: BAND_NODE_H, data: { label: `#${event.sequence_number} ${EVENT_LABEL[event.event_type]}`, zone: "other", event } });
    });
    height += LABEL_H + 4 + Math.ceil(other.length / zoneOrder.length) * BAND_PITCH;
  }
  return { nodes, edges, height };
}
