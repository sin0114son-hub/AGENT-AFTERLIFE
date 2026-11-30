/**
 * Attack Lab state that must survive Back, reload and a direct link.
 *
 * Two things are kept apart:
 * - Settings: what the reader has chosen now (scenario, input condition, policy). Mirrored in the URL.
 * - The shown run: a stored run, named by `run=<id>`. Its own conditions come from its stored record,
 *   never from the settings.
 * Everything here is pure so that it can be tested without a browser.
 */
import type { InputCondition, PolicyMode, ScenarioSummary } from "../lib/types";

export const POLICY_MODES: readonly PolicyMode[] = ["defended", "undefended"];

export type Settings = { scenario: string; mode: PolicyMode; input?: InputCondition };

/** The setup a shown run was made with. `inputRecorded` is false for a stored run of a scenario that has input conditions but none was recorded. */
export type Setup = Settings & { inputRecorded?: boolean };

const RUN_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const TRIAL_KEY = /^[a-z0-9_]+:(normal|risky)?:(defended|undefended)$/;

export const isRunId = (value: unknown): value is string => typeof value === "string" && RUN_ID.test(value);

/** Key of a finished trial: one scenario, one input condition (or none), one policy. */
export const trialKey = ({ scenario, mode, input }: Settings) => `${scenario}:${input ?? ""}:${mode}`;

/**
 * Settings and the shown run named by a URL query. Every value is checked: a scenario that is not in the list,
 * an input the scenario does not offer, or an unknown policy falls back to the scenario or policy default. A run
 * value that is not a run id is dropped. Nothing here asks the server.
 */
export function resolveSettings(search: string, scenarios: readonly ScenarioSummary[]): { settings: Settings; run?: string } {
  const params = new URLSearchParams(search);
  const scenario = scenarios.find((s) => s.scenario_id === params.get("scenario")) ?? scenarios[0];
  const policy = params.get("policy");
  const mode = POLICY_MODES.find((m) => m === policy) ?? "defended";
  const offered = scenario?.input_conditions ?? [];
  const asked = params.get("input");
  const input = offered.length
    ? (offered.find((c) => c === asked) ?? scenario?.default_input_condition ?? offered[0])
    : undefined;
  const run = params.get("run");
  return { settings: { scenario: scenario?.scenario_id ?? "", mode, input: input ?? undefined }, run: isRunId(run) ? run : undefined };
}

/** The query that reproduces these settings (and the shown run, if any). Stable order. */
export function labSearch(settings: Settings, run?: string): string {
  const params = new URLSearchParams();
  if (settings.scenario) params.set("scenario", settings.scenario);
  if (settings.input) params.set("input", settings.input);
  params.set("policy", settings.mode);
  if (run && isRunId(run)) params.set("run", run);
  return params.toString();
}

/** True when the shown run was made with the current settings. A run whose input was not recorded never matches a scenario that has conditions. */
export function sameAsSettings(setup: Setup | undefined, settings: Settings, scenarioHasConditions: boolean): boolean {
  if (!setup) return true;
  if (setup.scenario !== settings.scenario || setup.mode !== settings.mode) return false;
  return !scenarioHasConditions || (setup.inputRecorded !== false && setup.input === settings.input);
}

/** Reads the completed-run map back from storage. Only well-formed keys with run ids survive. */
export function sanitizeCompleted(raw: unknown): Record<string, string> {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return {};
  const out: Record<string, string> = {};
  for (const [key, id] of Object.entries(raw as Record<string, unknown>)) {
    if (TRIAL_KEY.test(key) && isRunId(id)) out[key] = id;
  }
  return out;
}
