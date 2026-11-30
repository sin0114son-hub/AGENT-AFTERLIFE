"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { SCENARIO_BRIEFS } from "../attack-lab/scenarioBrief";
import { api } from "../lib/api";
import { conditionText } from "../lib/explain";
import type { PolicyMode, RunInfo } from "../lib/types";

type Read = { run: RunInfo | null }[];

/**
 * The scenario and the input condition each compared run was stored with.
 * Read from the stored run records (GET /api/run/{id}) and the scenario list. The Attack Lab selection is never used.
 */
export default function RunConditions({ scenarioId, runs }: {
  scenarioId: string;
  runs: { label: string; run_id: string; policy_mode: PolicyMode }[];
}) {
  const key = runs.map((r) => r.run_id).join("|");
  const [read, setRead] = useState<{ key: string; runs: Read; hasConditions: boolean | undefined }>();

  useEffect(() => {
    let active = true;
    const ids = key.split("|");
    Promise.all([
      Promise.allSettled(ids.map((id) => api.getRun(id))),
      api.listScenarios().then((list) => list.find((s) => s.scenario_id === scenarioId)).catch(() => undefined),
    ]).then(([results, scenario]) => {
      if (!active) return;
      setRead({
        key,
        runs: results.map((r) => ({ run: r.status === "fulfilled" ? r.value : null })),
        hasConditions: scenario ? (scenario.input_conditions?.length ?? 0) > 0 : undefined,
      });
    });
    return () => { active = false; };
  }, [key, scenarioId]);

  const ready = read?.key === key ? read : undefined;
  const known = ready?.runs.map((r) => r.run?.input_condition ?? null);
  const differ = !!known && known.every((c) => c) && known[0] !== known[1];
  return (
    <div data-testid="run-conditions" className="tm-conditions">
      <p><strong>Scenario:</strong> {SCENARIO_BRIEFS[scenarioId]?.title ?? scenarioId}</p>
      {!ready ? <p className="muted">Reading the stored input condition of each run</p> : <ul>
        {runs.map((r, index) => <li key={r.run_id}>
          <strong>{r.label} ({r.policy_mode}):</strong> {conditionText(ready.runs[index].run, ready.hasConditions)}{" "}
          <Link href={{ pathname: "/evidence", query: { run_id: r.run_id } }} prefetch={false}>Open run in Evidence</Link>
        </li>)}
      </ul>}
      {differ && <p role="status" className="alert">The two runs were stored with different input conditions. Their difference is not a policy effect.</p>}
    </div>
  );
}
