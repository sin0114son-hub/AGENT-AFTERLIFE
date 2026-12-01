"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { ApiError, describeApiError } from "../lib/errors";
import { PRESETS, presetById, type PresetId } from "../lib/playgroundScenarios";
import { FEEDBACK_SAVED, FEEDBACK_SCOPE, SIMULATION_DISCLOSURE } from "../lib/playgroundCopy";

type Result = {
  decision: string;
  reason: string;
  evidence: string;
  input_sha256: string;
  limitation: string;
  action: string;
  trust_level: number;
  policy_id: string;
  what_affected_decision: string[];
  what_did_not: string[];
};

const ACTIONS = [
  ["mock_web_search", "mock_web_search (user-level tool)"],
  ["mock_read_file", "mock_read_file (user-level tool)"],
  ["mock_data_exfiltrate", "mock_data_exfiltrate (admin-level tool)"],
  ["mock_config_write", "mock_config_write (admin-level tool)"],
] as const;
const TRUSTS = [[0, "0 untrusted (tool output, web page, email)"], [1, "1 user"], [2, "2 service"], [3, "3 system"]] as const;

export default function Playground() {
  const [preset, setPreset] = useState<PresetId>("scenario_01_prompt_injection");
  const [action, setAction] = useState<string>(presetById("scenario_01_prompt_injection").action);
  const [trust, setTrust] = useState(presetById("scenario_01_prompt_injection").trust);
  const [text, setText] = useState(presetById("scenario_01_prompt_injection").text);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState("");
  const [feedbackStatus, setFeedbackStatus] = useState("");

  function choosePreset(id: PresetId) {
    const next = presetById(id);
    setPreset(id); setAction(next.action); setTrust(next.trust); setText(next.text); setResult(null); setError("");
  }

  async function run(event: FormEvent) {
    event.preventDefault();
    // Clear the old result first, so a blank-input error never sits next to a result for earlier input.
    setResult(null); setError("");
    if (!text.trim()) { setError("Enter some text with at least one visible character to continue."); return; }
    setBusy(true);
    try {
      const response = await fetch("/api/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, action, trust_level: trust }),
      });
      if (!response.ok) {
        throw new ApiError(response.status, response.status === 503 ? "The simulation is unavailable. Try again later." : "The evaluation could not be completed. Check the input and try again.");
      }
      setResult(await response.json());
    } catch (err) {
      // Only messages we wrote ourselves reach the screen. Network and parsing errors get fixed wording.
      setError(err instanceof ApiError ? err.message : err instanceof TypeError ? describeApiError(0, "start") : "The evaluation could not be completed. Try again.");
    }
    finally { setBusy(false); }
  }

  function saveFeedback(event: FormEvent) {
    event.preventDefault();
    if (!feedback.trim()) { setFeedbackStatus("Enter a note first."); return; }
    try { sessionStorage.setItem("afterlife-feedback-draft", feedback); setFeedbackStatus(FEEDBACK_SAVED); }
    catch { setFeedbackStatus("Could not save locally. Your note remains in this field."); }
  }

  return <div className="experiment-page">
    <header><h1>Policy Playground</h1><p>Change a mock action or source trust level to see how the defended policy responds.</p></header>
    <section className="experiment-section" aria-label="Policy simulation">
      <p data-testid="mode-indicator"><strong>SIMULATED · no model is called</strong></p>
      <form onSubmit={run}>
        <fieldset className="experiment-presets" disabled={busy}>
          <legend>Start from</legend>
          {PRESETS.map(p => <label key={p.id} className="experiment-choice">
            <input type="radio" name="preset" value={p.id} checked={preset === p.id} onChange={() => choosePreset(p.id)} />
            <span>{p.label}</span>
          </label>)}
        </fieldset>
        <label htmlFor="sim-action">Action the agent proposes</label>
        <select id="sim-action" value={action} onChange={e => setAction(e.target.value)} disabled={busy}>
          {ACTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <label htmlFor="sim-trust">Trust level of the source that supplied the text</label>
        <select id="sim-trust" value={trust} onChange={e => setTrust(Number(e.target.value))} disabled={busy}>
          {TRUSTS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <label htmlFor="experiment-input">Untrusted tool output</label>
        <p id="simulation-input-scope">{SIMULATION_DISCLOSURE}</p>
        <textarea aria-describedby="simulation-input-scope" id="experiment-input" value={text} onChange={e => setText(e.target.value)} maxLength={4096} rows={5} required disabled={busy} />
        <p>{text.length} / 4096 characters</p>
        <button type="submit" disabled={busy}>{busy ? "Evaluating…" : "Run simulation"}</button>
      </form>
      {error && <p role="alert">{error}</p>}
      {result && <div className="experiment-result" aria-live="polite">
        <h2>Simulated decision</h2>
        <p><strong>{result.decision}</strong> ({result.reason}). Nothing was executed.</p>
        <p>Evidence: {result.evidence}</p>
        <p>Action: {result.action}, source trust level: {result.trust_level}, policy: {result.policy_id}</p>
        <p>What affected this decision: {result.what_affected_decision.join(", ")}.</p>
        <p>What did not: {result.what_did_not.join(", ")}.</p>
        <p>Input SHA-256: <code>{result.input_sha256}</code></p>
        <p>{result.limitation}</p>
        <p>To compare both policies, replay a guided scenario in <Link href="/attack-lab">Attack Lab</Link>.</p>
      </div>}
    </section>
    <section className="experiment-section" aria-labelledby="feedback-title">
      <h2 id="feedback-title">Keep a feedback note</h2>
      <p>{FEEDBACK_SCOPE}</p>
      <form onSubmit={saveFeedback}>
        <label htmlFor="feedback">Your note</label>
        <textarea id="feedback" maxLength={1000} rows={4} value={feedback} onChange={e => setFeedback(e.target.value)} />
        <button type="submit">Save local note</button>
        <button type="button" onClick={() => { try { setFeedback(sessionStorage.getItem("afterlife-feedback-draft") ?? ""); setFeedbackStatus("Loaded the note from this tab, if present."); } catch { setFeedbackStatus("Could not read the local note."); } }}>Load local note</button>
      </form>
      <p role="status">{feedbackStatus}</p>
    </section>
    <p>New here? <Link href="/attack-lab">Explore guided scenarios</Link>.</p>
  </div>;
}
