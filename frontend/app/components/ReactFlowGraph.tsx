"use client";

import { useEffect, useId, useMemo } from "react";
import { Handle, Position, ReactFlow, ViewportPortal, useReactFlow, useStore, type NodeProps } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { buildGraph, GRAPH_WIDTH, NODE_H, ROW0_Y, ROW_PITCH, ZONES, type AuditNode } from "../lib/graphUtils";
import type { AgentEvent } from "../lib/types";

type SelectableNode = AuditNode & { data: AuditNode["data"] & {
  active?: boolean;
  latest?: boolean;
  onSelect?: (id: string) => void;
} };

const toolLabels: Readonly<Record<string, string>> = {
  mock_read_config: "Read configuration",
  mock_config_write: "Admin config change",
  mock_web_search: "Search the web",
  mock_data_exfiltrate: "Request data export",
};

const networkLayers = [6, 9, 11, 10, 12, 10, 12, 10, 11, 9, 6].map((count, layer, layers) =>
  Array.from({ length: count }, (_, index) => ({
    x: 22 + layer * (GRAPH_WIDTH - 44) / (layers.length - 1),
    y: 38 + index * 291 / (count - 1) + Math.sin(layer * 3 + index * 1.8) * 9,
    radius: 2 + ((index + layer) % 4) * 0.65,
  })),
);

const networkPath = networkLayers.slice(0, -1).flatMap((layer, layerIndex) =>
  layer.flatMap(({ x, y }, index) => {
    const next = networkLayers[layerIndex + 1];
    const center = Math.round(index * (next.length - 1) / (layer.length - 1));
    return next.slice(Math.max(0, center - 2), center + 3).map((target) => {
      const middle = (x + target.x) / 2;
      return `M${x},${y}C${middle},${y} ${middle},${target.y} ${target.x},${target.y}`;
    });
  }),
).join(" ");

function ConceptNetwork() {
  const mask = useId();
  return (
    <svg className="concept-network" aria-hidden="true" focusable="false"
      width={GRAPH_WIDTH} height={346} viewBox={`0 0 ${GRAPH_WIDTH} 346`}>
      <defs>
        <mask id={mask}>
          <rect width={GRAPH_WIDTH} height={346} fill="white" />
          {[ROW0_Y, ROW0_Y + ROW_PITCH, ROW0_Y + 2 * ROW_PITCH].map(y =>
            <rect key={y} y={y - 10} width={GRAPH_WIDTH} height={61} fill="black" />,
          )}
        </mask>
      </defs>
      <g mask={`url(#${mask})`}>
        <path d={networkPath} />
        {networkLayers.map((layer) => layer.map(({ x, y, radius }) =>
          <circle key={`${x}:${y}`} cx={x} cy={y} r={radius} />,
        ))}
      </g>
    </svg>
  );
}

function AuditGraphNode({ data, positionAbsoluteX, positionAbsoluteY, width, height }: NodeProps<SelectableNode>) {
  const { label, lines, zone, event, execution, active, onSelect } = data;
  const { getZoom, setCenter } = useReactFlow();

  if (zone === "header") return <div className="graph-zone" data-zone="header"><strong>{label}</strong></div>;
  if (zone === "rowlabel") return <div className="graph-rowlabel" data-zone="rowlabel">{label}</div>;

  const denied = event?.event_type === "TOOL_CALL_DENIED";
  const glyph = (
    <span className="signal-glyph" aria-hidden="true">
      <svg viewBox="0 0 32 32" fill="none" stroke="currentColor" strokeWidth="1.8">
        {zone === "proposal" && <><circle cx="16" cy="16" r="11" /><circle cx="16" cy="16" r="4" /></>}
        {zone === "policy" && (denied
          ? <><path d="M16 2 30 16 16 30 2 16Z" /><path d="m12 12 8 8m0-8-8 8" /></>
          : <><circle cx="16" cy="16" r="13" /><path d="m10 16 4 4 8-8" /></>)}
        {execution && <><rect x="5" y="5" width="22" height="22" rx="3" /><path d="M12 16h8" /></>}
        {zone === "other" && <circle cx="16" cy="16" r="5" />}
      </svg>
    </span>
  );
  const action = zone === "proposal" && event?.tool_name ? toolLabels[event.tool_name] : undefined;
  const title = action ? `#${event?.sequence_number} ${action}` : label;
  const detail = lines?.map((line, index) => (
    <span key={index}>{line === "Source: user_input" ? "Source: user input" :
      line === "Source: tool_output" ? "Source: mock tool output" : line}</span>
  ));
  return (
    <>
      {(zone === "policy" || zone === "result") && <Handle type="target" position={Position.Left} isConnectable={false} style={{ left: "50%", top: 21, pointerEvents: "none" }} />}
      {event && !execution ? (
        <button
          type="button"
          className="graph-node nodrag nopan"
          data-event-id={event.event_id}
          data-kind={event.event_type}
          data-latest={data.latest || undefined}
          data-zone={zone}
          aria-pressed={active}
          aria-controls="audit-event-detail"
          onFocus={({ currentTarget }) => {
            if (!currentTarget.matches(":focus-visible") || !width || !height) return;
            requestAnimationFrame(() => {
              if (document.activeElement !== currentTarget) return;
              const frame = currentTarget.closest(".graph-frame")?.getBoundingClientRect();
              const node = currentTarget.getBoundingClientRect();
              if (frame && (node.top < frame.top || node.bottom > frame.bottom || node.left < frame.left || node.right > frame.right)) {
                const zoom = Math.min(getZoom(), (frame.width - 16) / width);
                void setCenter(positionAbsoluteX + width / 2, positionAbsoluteY + height / 2, { zoom, duration: 0 });
              }
            });
          }}
          onClick={() => onSelect?.(event.event_id)}
        >
          {glyph}<span className="signal-copy"><strong>{title}</strong>{detail}</span>
        </button>
      ) : (
        <div className="graph-node" data-zone={zone}
          data-executed-event-id={execution ? event?.event_id : undefined}>
          {glyph}<span className="signal-copy"><strong>{title}</strong>{detail}</span>
        </div>
      )}
      {(zone === "proposal" || zone === "policy") && <Handle type="source" position={Position.Right} isConnectable={false} style={{ right: "50%", top: 21, pointerEvents: "none" }} />}
    </>
  );
}
const nodeTypes = { audit: AuditGraphNode };

function GraphControls() {
  const { setViewport, zoomIn, zoomOut, fitView } = useReactFlow();
  const width = useStore((state) => state.width);

  useEffect(() => {
    if (width > 0) void setViewport({ x: Math.max(12, (width - GRAPH_WIDTH) / 2), y: 12, zoom: Math.min(1, (width - 24) / GRAPH_WIDTH) });
  }, [setViewport, width]);

  return (
    <div className="graph-controls" role="group" aria-label="Graph view">
      <button type="button" className="action" aria-label="Zoom in" onClick={() => void zoomIn()}>+</button>
      <button type="button" className="action" aria-label="Zoom out" onClick={() => void zoomOut()}>−</button>
      <button type="button" className="action" onClick={() => void fitView({ padding: 0.12, maxZoom: 1 })}>Fit graph</button>
    </div>
  );
}

export default function ReactFlowGraph({ events, selectedId, onSelect, running }: {
  events: AgentEvent[];
  running: boolean;
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  const { nodes, edges, height } = useMemo(() => buildGraph(events, running), [events, running]);
  const boundaryEnd = nodes.find((node) => node.data.zone === "rowlabel")?.position.y ?? height;
  const latest = running ? events.at(-1)?.event_id : undefined;
  const visibleEdges = useMemo(() => edges.map((edge) => ({
    ...edge,
    className: (edge.target === `event-${latest}` || edge.target === `execution-${latest}`) ? `${edge.className} edge-arrival` : edge.className,
  })), [edges, latest]);
  const selectableNodes = useMemo(() => nodes.map((node) => ({
    ...node,
    handles: [
      { type: "target" as const, position: Position.Left, x: (node.width ?? 0) / 2, y: 21 },
      { type: "source" as const, position: Position.Right, x: (node.width ?? 0) / 2, y: 21 },
    ],
    data: { ...node.data, latest: node.data.event?.event_id === latest && !!latest, active: node.data.event?.event_id === selectedId, onSelect },
  })), [nodes, selectedId, onSelect, latest]);

  return (
    <ReactFlow<SelectableNode>
      nodes={selectableNodes}
      edges={visibleEdges}
      nodeTypes={nodeTypes}
      nodesDraggable={false}
      nodesConnectable={false}
      elementsSelectable={false}
      nodesFocusable={false}
      edgesFocusable={false}
      disableKeyboardA11y
      zoomOnScroll={false}
      zoomOnDoubleClick={false}
      minZoom={0.35}
      proOptions={{ hideAttribution: true }}
    >
      <ViewportPortal>
        <ConceptNetwork />
        <div className="signal-boundary" aria-hidden="true" style={{ left: ZONES.policy.x + ZONES.policy.width / 2, top: 38, height: Math.max(NODE_H, boundaryEnd - 40) }} />
      </ViewportPortal>
      <GraphControls />
    </ReactFlow>
  );
}
