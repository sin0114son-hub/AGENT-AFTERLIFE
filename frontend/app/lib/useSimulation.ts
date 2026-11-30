"use client";
import { useCallback, useRef, useState } from "react";
import { api } from "./api";
import type { AgentEvent, RunInfo, RunStatus, PolicyMode, InputCondition } from "./types";
import { userMessage } from "./errors.ts";

export interface SimulationState {
  status: RunStatus | "idle" | "DISCONNECTED";
  runId: string | null;
  events: AgentEvent[];
  error: string | null;
}
export function useSimulation() {
  const [state, setState] = useState<SimulationState>({status: "idle", runId: null, events: [], error: null});
  const current = useRef<AbortController | null>(null);
  const start = useCallback((scenarioId: string, mode: PolicyMode, condition?: InputCondition) => {
    current.current?.abort();
    const controller = new AbortController();
    current.current = controller;
    setState({status: "RUNNING", runId: null, events: [], error: null});
    void api.startRun(scenarioId, mode, controller.signal, (event) => {
      if (current.current !== controller) return;
      setState(prev => ({...prev, runId: event.run_id, events: [...prev.events, event]}));
    }, condition).then(({run, events}) => {
      if (current.current === controller) setState({status: run.status, runId: run.run_id, events, error: null});
    }).catch((error: unknown) => {
      if (current.current !== controller) return;
      if (controller.signal.aborted) {
        setState(prev => ({...prev, status: "CANCELLED", error: "Cancelled locally; server status may differ."}));
      } else {
        const message = userMessage(error, "start");
        setState(prev => ({...prev, status: prev.runId ? "DISCONNECTED" : "ERROR", error: message}));
      }
    });
  }, []);
  const abort = useCallback(() => current.current?.abort(), []);
  /** Shows a run that is already stored, with exactly its stored status and events. No stream is attached to it. */
  const restore = useCallback((run: RunInfo, events: AgentEvent[]) => {
    current.current?.abort();
    current.current = null;
    // A stored run that is still CREATED or RUNNING is not being received by this tab.
    const status = run.status === "CREATED" || run.status === "RUNNING" ? "DISCONNECTED" : run.status;
    setState({status, runId: run.run_id, events, error: null});
  }, []);
  return [state, {start, abort, restore}] as const;
}
