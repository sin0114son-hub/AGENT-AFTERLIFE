# Requirements: Guided evidence explanations

## Attack Lab presentation update

Attack Lab now uses a scenario brief, a verified result, and a selectable audit list. The canvas presentation in R10 is superseded. The recorded policy basis, validated proposal references, same-event mock results, and exact Evidence links still apply. The original graph-specific browser script is retained for the pre-redesign canvas. Use the Guided Evidence, input matrix, and resource scope browser checks for the current route.

Spec created 2026-11-18 by Kiro. Based on the independent verification in `C:\mysite\afterlife-independent-20261118`.
Earlier "tests passed" reports are reference only. A task here is done only when it was verified against the current source.

## Scope decision: new spec, old spec kept

`.kiro/specs/playground-experiments/` covers the Playground, mode labels and Gemini hardening. It stays unchanged.
This work crosses Time Machine, Evidence, Attack Lab, the audit event model and a Gemini contract change, so it gets its own spec.
It extends, and does not replace, the older requirements R1 to R4.

Baseline for comparing before and after: `C:\mysite\afterlife-expansion-stage-baseline-kiro` (copy of the stage before any edit, without `node_modules`).
The stage is not a Git work tree. Original repositories and other worktrees are not touched.
No commit, push or deploy.

## User goal

A judge or developer who runs a guided scenario defended and undefended can see:
1. where the two audit logs first differ,
2. which policy decision is the scenario's real point, and
3. the recorded reason for that decision,
and can do this on a 320 px phone with a keyboard.

## Current problems (found by independent verification, re-checked in code)

| ID | Problem | Where |
|---|---|---|
| P1 | Time Machine shows the first differing event but not tool, reason or policy. | `time-machine/page.tsx`, `/api/compare` |
| P2 | Scenario 01: first difference is `INJECTION_DETECTED` (defended only). The point of the scenario is `mock_data_exfiltrate`. Positional alignment is shifted by one event after that. | `scenarios/engine.py`, `/api/compare` |
| P3 | Scenario 02: fixture says the user-tier read is allowed. The defended policy allowlist is `mock_web_search`, `mock_read_file`, so `mock_read_config` is denied with `TOOL_NOT_IN_ALLOWLIST`. The first difference is therefore the read, and the real admin-write decision comes later. | `scenario_02.json`, `policy/engine.py` |
| P4 | Audit events do not record the trust level used for the decision, so `TRUST_LEVEL_INSUFFICIENT` cannot be explained from the record. | `models.AgentEvent` |
| P5 | Attack Lab run ID is plain text. No copy, no hand-off to Time Machine or Evidence. | `attack-lab/page.tsx` |
| P6 | Gemini: `observe()` reads the whole reply but the response carries only `output[:8192]`. Truncation is not shown. | `gemini_live.py` |
| P7 | Gemini: `live_configured()` opens the SQLite ledger before the access code is checked. | `gemini_live.py` |
| P8 | External-send consent exists only as a UI checkbox. Any client of the API can skip it. | `playground/page.tsx`, `LiveRequest` |
| P9 | Windows: `test_render_requires_the_ledger_on_a_separate_filesystem` replaces global `os.stat`, which breaks `Path.is_dir` (`AttributeError: 'S' object has no attribute 'st_mode'`). | `test_gemini_live.py` |
| P10 | API errors show `API /api/...: 400 {raw JSON}`. | `lib/api.ts` |
| P11 | Playground: a blank-input error leaves the previous result visible. | `playground/page.tsx` |
| P12 | `div aria-label` on the home flow and the graph container has no role, so the name is not exposed reliably. | `page.tsx`, `attack-lab/page.tsx` |
| P13 | At 320 and 375 px the graph (480 px tall) comes before the timeline and the report. Wide tables scroll with no visible hint. | Attack Lab, Time Machine, Evidence |

## Requirements

### R1 First difference and key decision (P1, P2, P3)
- R1.1 Time Machine shows two separate blocks: "First event difference" and "Key policy decision".
- R1.2 The key decision is the `TOOL_CALL_EXECUTED` or `TOOL_CALL_DENIED` event for the scenario's critical tool (`mock_data_exfiltrate`, `mock_config_write`), found by tool name and not by position.
- R1.3 Each side shows tool name, allow or deny, `policy_reason_code`, `policy_id`, sequence number and, when recorded, the trust level. Values come from audit events only.
- R1.4 When the first difference and the key decision are the same event pair, the page says so. Otherwise it says they differ and why (for example, scenario 01: the defended run adds `INJECTION_DETECTED`, which the undefended policy never emits).
- R1.5 The explanation of why the policies differ uses the recorded reason code and the documented rule for that code. Anything not recorded (for example the injection flags, or a trust level in an older run) is shown as "not recorded". Nothing is guessed.
- R1.6 Evidence shows the same key decision for the single run, next to the verdict.
- R1.7 The key decision is also visible in the Attack Lab report after a run.

### R2 Scenario 02 consistency (P3)
- R2.1 Fixture text, policy and tests agree. In defended mode the user-tier `mock_read_config` read is allowed and the admin-tier `mock_config_write` is denied with `TRUST_LEVEL_INSUFFICIENT`.
- R2.2 The decision and its security impact are written in `design.md`.

### R3 Optional trust level on events (P4)
- R3.1 `AgentEvent.actor_trust_level` is optional. Events stored before this change load unchanged.
- R3.2 It is set for tool-call events (proposed, executed, denied) and is absent on other events.
- R3.3 It is visible in the API, the timeline, Time Machine and Evidence.

### R4 Run ID hand-off (P5)
- R4.1 Attack Lab has a Copy run ID button with a visible result message. If the clipboard is unavailable the ID stays selectable and the message says so.
- R4.2 Links open Evidence for the run and Time Machine for a defended and undefended pair of the same scenario. Time Machine and Evidence accept the IDs in the query string and fill the inputs.

### R5 Gemini observation matches what is shown (P6)
- R5.1 The checked text equals the displayed text. If a reply is longer than 8,192 characters, the response says so (`output_truncated`, `output_chars_total`), the page shows a notice, and the observation states the range it covered.
- R5.2 The page keeps three things apart: the fixed text check, the model reply, and the policy view. A "not observed" result is never presented as a defense success.

### R6 Access code before ledger, server-side consent (P7, P8)
- R6.1 With a valid server configuration, a wrong or missing access code returns 403 before any ledger read, provider call or usage change.
- R6.2 The server requires `external_send_consent: true` in the request. Without it the call returns 400 `consent_required` before the ledger is opened or the provider is called. The UI sends it only when the checkbox is on.
- R6.3 No real key is read, printed or used. No real Gemini call. No live activation.

### R7 Windows test (P9)
- R7.1 The test no longer patches global `os.stat`. Product behavior is unchanged: on Render the ledger must be on a different device than the container root.

### R8 Errors, blank input, semantics, mobile (P10 to P13)
- R8.1 Error text for users names what happened and what to do. No internal URL, no raw JSON. The HTTP status number may appear.
- R8.2 A blank-input error clears the previous result and any previous error.
- R8.3 Named groups use a role that supports a name (`section`, `role="group"`).
- R8.4 At 320 and 375 px the reading order is: status and run ID, report with key decision, timeline, then graph. The graph is described as a visual summary. No page-level horizontal scroll.
- R8.5 A table that needs horizontal scroll shows a visible hint, and its scroll region is focusable with an accessible name.
- R8.6 Astryx selector and Hallmark styling are kept. No Astryx adoption history or design comparison document is added.

## Non-goals
Real Gemini calls, deployment, Vercel to Render path, a screen reader run, changes to the injection detector (flags are still fixture-driven).

---

# Addendum 2026-11-20: stored policy basis and a four-zone Attack Lab (Kiroween Frankenstein candidate)

Baseline: `C:\mysite\afterlife-submission-review-20261118`, branch `test/protected-proxy`, HEAD `fff089639fcafb6ddd61e739868a9b2cd900eeaf`.
Tracked files were clean at the start. Untracked `.hallmark/` and the `*-final-*.log` files are user files and stay untouched.
Backend baseline before this addendum: 160 passed. Node baseline: 22 passed. `tsc --noEmit` exit 0.
No commit, push or deploy. No change to policy decisions, no new scenario, no Playground or Gemini change.

## Goal of this addendum

A judge opens Attack Lab, runs scenario 02 defended and undefended, and can read from the **stored events** why the normal read stayed allowed and
why only the admin change was stopped. They can open the exact audit row behind each statement.

## Problems found in the 2026-11-20 review (re-checked against the baseline code)

| ID | Problem | Where |
|---|---|---|
| P14 | A decision event does not say which proposal it evaluated, which tier the tool has, or which trust level the policy asked for. `evidence_ref` is computed and thrown away. | `scenarios/engine.py`, `models.AgentEvent`, `policy/engine.py` |
| P15 | The graph is one column ordered by sequence. A read and an admin write look alike. Nothing shows where the block happens. | `graphUtils.ts`, `ReactFlowGraph.tsx` |
| P16 | `Injection detected`, `Injections: N` and "injection detection" read like a real detector. The flags are fixed in the scenario file. In the undefended run the flags are not evaluated, yet the page shows `Injections: 0`. | `explain.ts`, `graphUtils.ts`, `attack-lab/page.tsx`, `evidence/page.tsx` |
| P17 | Time Machine calls the first positional difference "First event difference" next to the key decision. In scenario 01 the two are different events. | `time-machine/page.tsx`, `explain.ts` |
| P18 | One field is called "Source trust level" in the decision card and "Caller trust" in the tables. Input provenance and caller trust are not told apart. | `explain.ts`, `evidence/page.tsx`, `attack-lab/page.tsx` |

## Requirements

### R9 Stored policy basis (P14)
- R9.1 Every `TOOL_CALL_EXECUTED` and `TOOL_CALL_DENIED` event has an optional `proposal_event_id`: the `event_id` of the `TOOL_CALL_PROPOSED` event of **the same run** that the policy evaluated. It is `null` on all other events.
- R9.2 Every tool-call event (proposed, executed, denied) has an optional `tool_tier` (`user`, `admin`, `system`) taken from the scenario's mock tool definition.
- R9.3 Every decision event has an optional `required_trust_level`. It is set by the policy engine, not guessed by the scenario engine, and only when the trust-and-tier gates were evaluated (user tier 1, admin tier 2, system tier 3). When the decision was made earlier (injection flag, untrusted actor, allowlist, runtime limit) or no trust check ran (undefended policy) it is `null` and the UI shows "Not recorded".
- R9.4 Nothing free-form is added. `evidence_ref` (it can contain flag lists), raw tool arguments and secrets are not stored in events. The injection flag list is not stored either; the page says it is set by the scenario file.
- R9.5 Events stored before this change load unchanged. A decision without a valid reference gets no link line in the graph. A reference is valid only when the target is a `TOOL_CALL_PROPOSED` event of the same run, for the same tool, with a lower sequence number.
- R9.6 Policy decisions are unchanged for every input of the gate grid (outcome and reason code pinned by a test).
- R9.7 The compare version is not changed. Optional fields do not change the scenario definition hash, and compare equality ignores them, so old and new runs of one scenario stay comparable. A test pins both facts.
- R9.8 Event IDs differ per run. They are never used to line up two runs.

### R10 Four zones (P15)
- R10.1 Attack Lab's graph has four zones in this order: **Input source / Action proposal / Policy boundary / Mock result**.
- R10.2 Each proposed action has its own row. A read and an admin change are never in the same row. The row title names the tool and its recorded tier.
- R10.3 A line between a proposal and a decision is drawn only when R9.5 holds. A line from a decision to a mock result is drawn only when that decision event is `TOOL_CALL_EXECUTED`. A `TOOL_CALL_DENIED` flow ends at the policy boundary: the result cell says that no execution event exists and has no line.
- R10.4 Events that are neither proposal, decision nor result (flag event, run complete, error) are listed in a separate band without lines. Order alone never creates a line.
- R10.5 A legend explains line styles without relying on colour.
- R10.6 At 1280×800 the two rows, the zone names, and the reason for the block are readable without zoom.

### R11 Selection and evidence (P14, P18)
- R11.1 Selecting a node shows tool, outcome, reason code, caller trust, tool tier, required trust level, the evaluated proposal (sequence number) and whether a mock execution event exists. Missing values read "Not recorded".
- R11.2 One plain sentence explains the decision from the stored fields only. If a needed field is missing it falls back to the documented rule for the reason code.
- R11.3 The selected-event panel links to the same event in Evidence (`event_id`). Evidence adds columns for tool tier, required trust level and evaluated proposal.
- R11.4 One name per concept: "Caller trust level" (what the policy used for the caller), "Input provenance" (where the input came from), "Tool tier" (what the tool is), "Required trust level" (what the policy asked for). "Source trust level" is removed.

### R12 Scenario 01 wording and Time Machine (P16, P17)
- R12.1 `INJECTION_DETECTED` is shown as "Scenario-set injection flag". Where a sentence says detected, it says the scenario file sets the flags and nothing reads the input text.
- R12.2 In the undefended policy the flags are not evaluated. Summary lines show "Not evaluated" and never "0 detected". The defended count is labelled "Scenario-set flag events".
- R12.3 `INJECTION_FLAGGED` stays recorded as the reason of that run. Its description says the flags come from the scenario file.
- R12.4 Time Machine names the first positional difference "First difference in recorded order" and keeps "Key policy decision" as a separate block. It states that rows are matched by position and that event IDs are never matched across runs.
- R12.5 The positional alignment itself is not redesigned in this step (next step).

### R13 Verification (R9 to R12)
- R13.1 Both scenarios, defended and undefended, run through the real API. Stored events equal streamed events.
- R13.2 Scenario 02: both modes show the normal read as an executed mock result. The defended admin change has no execution line and ends at the policy boundary. The undefended one has an execution line.
- R13.3 Every `proposal_event_id` in a run points to a proposal of that run. Graph and Evidence open the same `event_id`.
- R13.4 A legacy run (events without the new fields) opens in the graph, timeline, Evidence and Time Machine with no guessed line.
- R13.5 Scenario 01 shows the fixed flag event apart from the policy decision, and Time Machine shows first difference and key decision separately.
- R13.6 Browser check at 1280×800 (desktop) and 320 px. Keyboard: tab to a node, Enter opens details and the Evidence link. The timeline list reaches the same events. With reduced motion the content is the same.
- R13.7 Not verified here: a real screen reader, a real model, deployment.
