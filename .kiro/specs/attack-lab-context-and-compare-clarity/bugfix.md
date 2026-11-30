# Bugfix: three places where the screen lets a reader mix up what was run, what differed and what is unknown

Guided scenarios use fixed synthetic data and mock tools. Nothing here says a model read an input, chose an action or detected an attack. Normal/Risky is an input condition; defended/undefended is a policy condition. They stay separate controls and separate words.

Related specs read first: `guided-evidence-explanations` (Attack Lab, Evidence, Time Machine wording), `input-policy-matrix` (input conditions, four-run comparison), `run-completion-and-comparability` (proof of completion, generations). This spec extends them; it does not replace anything.

## Baseline (recorded before any change)
- Working copy `C:\mysite\afterlife-submission-review-20261118`, branch `test/protected-proxy`, HEAD `fff089639fcafb6ddd61e739868a9b2cd900eeaf`, 70 changed or untracked paths (list: `C:\Users\micby\afterlife-review-tmp\pre3-git-status.txt`; 164 files copied with SHA-256 to `pre-state-abc\` and `pre3-manifest.csv`, no DB, no env file, no `node_modules`). Git read with a per-command `safe.directory`; no global setting changed.
- The Attack Lab was redesigned after the previous task (`attack-lab/RunRecord.tsx`, `attack-lab/scenarioBrief.ts`, new `page.tsx`). Everything below was reproduced on that current source, built with `next build`, not taken from the earlier report.
- Backend `pytest backend` 339 passed and Node 45 passed were the last recorded results; they are rerun at the end.

## A. Current settings and the result of an earlier run are mixed

### Cause (confirmed)
`next.config.ts` has `cacheComponents: true`. Next keeps a route's React state when you leave it (React `<Activity>` in hidden mode) and re-runs its effects when you return ([Next docs, Cache Components, "Navigation with Activity"](https://nextjs.org/docs/app/api-reference/config/next-config-js/cacheComponents)). `attack-lab/page.tsx` runs a mount effect that sets the scenario from the URL `?scenario=`. On return it overwrites the chosen scenario with the one in the old link while the run result, the policy choice and the completed-run map keep their state. The settings are not in the URL and the shown run is not in the URL, so a reload loses both.

### Reproduced (current build, Edge, throwaway database)
1. Home, "Start a guided scenario" (scenario 02), run. Choose scenario 01 in the selector without starting: the scenario 02 result stays under the new selection with no sign that it is an earlier run.
2. Run 01 Risky defended, replay undefended, Compare, Evidence, browser Back twice: the selector shows scenario 02 and Undefended, the result shows 01 Risky Undefended. Normal is not offered (02 has no input condition), so the scenario has to be chosen again.
3. Reload: scenario back to 02, Defended, the result is gone.
4. `?scenario=...01&input=normal&policy=undefended` ignores `input` and `policy`.

### Expected behavior
- A1 Current settings (scenario, input, policy) and the shown run are two separate things. Settings are owned by the page and mirrored in the URL as `scenario`, `input`, `policy` (replace, not push). The shown run is mirrored as `run=<stored run id>`.
- A2 The conditions of a shown run come only from its stored record (`GET /api/run/{id}`: scenario, policy mode, input condition) or from the setup that started it in this tab. Never from the current settings.
- A3 On a settings change the earlier result stays visible, is labelled "Earlier run", names its own scenario, input and policy, and a note says it does not belong to the current settings. Nothing is deleted. Starting a run replaces it.
- A4 Returning (Back, reload, direct URL) restores settings from the URL (values are checked against the scenario list; an input that the scenario does not offer falls back to its default; unknown values fall back to defaults) and restores the shown run from `run=`. A stored run that does not exist is reported and not shown. A stored run that is not complete is shown with its record notice, never with a result.
- A5 Compare, matrix and Evidence links use the stored run IDs of the shown run. The map of completed runs is keyed by scenario, input and policy, holds only runs whose report proved completion, and is kept for the tab (session storage). A value that is not a run id is ignored.
- A6 "Replay <other policy>" applies the shown run's own scenario and input to the settings first, so it never starts a run from settings the reader did not see.
- A7 Cancel: a run without a stored ID offers no Evidence or compare link. A run with a stored ID keeps its link and says it stopped.
- Unchanged: run IDs, event IDs and all stored events; the layout of the replay settings; keyboard order.

## B. "First difference" does not say what it compares

### Cause (confirmed in code and in the browser)
`/api/compare` aligns events by position and compares `(event_type, actor, tool_name, policy_outcome)` only. A row whose result is equal but whose `policy_reason_code` differs is `SAME`. The page shows the first non-`SAME` row as the first difference. The reason difference appears only as "Reasons differ" in the last table cell far below. Scenario 02: row #2 (read configuration) is allowed in both runs with different recorded reasons; the page says the first difference is #4 and never says #2 differs in its reason.

### Expected behavior
- B1 A summary at the top of the result states, from the stored events: the fields that were compared (event type, actor, tool and policy outcome), the first row that differs in them, every row with the same result and a different recorded reason (with Evidence links to the exact events of both runs), and the key decisions of both runs matched by tool, not by row.
- B2 The first-difference section repeats which fields it compared and that recorded reason codes are not among them.
- B3 Existing headings and the `key-relation` sentences stay as they are (other tests and users rely on them). The comparison itself (API, alignment, fields) is not changed.
- B4 Where the policy revision is not shown to be the same (`comparability.policy_revision` is not `SAME`), the summary does not describe a difference as a policy effect. The existing note stays.
- B5 Nothing says one row caused another. Row order is stated as recorded order.

## C. "No target decision" hides three different facts

### Cause (confirmed)
Attack Lab says "The audit record contains no target decision."; Evidence says "never reached the key decision"; Time Machine says "No allow or deny decision ... is recorded". A Normal run that never proposed the export, a record that stops after the proposal and a record that does not prove it ended all read the same. Time Machine also does not show the stored scenario and input condition of either run.

### Expected behavior
`targetStatus(events, tool, scenario, complete, key)` gives exactly one of:
- C1 `decided`: an allow or deny event of the target exists. The decision card shows it (as before).
- C2 `not_proposed`: the record is proven complete, and no event of the target tool (for scenario 03 only the restricted resource) exists. Text: the scenario did not propose the target in this run, so there is no decision for it. It is not a block.
- C3 `proposed_no_decision`: the record is proven complete, the target was proposed, and no allow or deny event is stored for it. Text: outcome cannot be stated.
- C4 `unverifiable`: the record does not prove the run ended (or the server did not name the target tool). Text: whether the target was proposed cannot be said. No verdict.
- C5 Completion is the stored `record_complete` when the report has it; in a two-run comparison the API already refuses runs that are not proven complete, and the page also checks that each side ends in a single `RUN_COMPLETE` with no fault event. No guess from order.
- C6 Time Machine shows, per run, the scenario and the stored input condition: the condition's label; "not recorded" for a run stored before conditions were recorded in a scenario that has them; "fixed by the scenario" for a scenario without them; "could not be checked" when the run record cannot be read. The current Attack Lab selection is never used. Data: `GET /api/run/{id}` and `GET /api/scenarios`, both existing. No backend change.

## Requirement to test map
| Requirement | Test |
|---|---|
| A1, A4 URL parse and build, fallback, fixed-input scenario | `frontend/labState.test.mjs` |
| A3, A5 settings match, completed map sanitising | `frontend/labState.test.mjs` |
| A1 to A7 in a browser, Back/reload/direct URL/cancel | `frontend/tests/lab_context_browser.py` (also run before the fix: `afterlife-review-tmp\abc_flow.py before`) |
| B1 to B5 text and reason rows | `frontend/compareClarity.test.mjs` (`reasonDifferences`, `COMPARED_FIELDS`), `lab_context_browser.py` |
| C1 to C5 classification | `frontend/compareClarity.test.mjs` (`targetStatus`: complete, partial, undecided, scenario 03, no tool), `lab_context_browser.py` |
| C6 | `frontend/compareClarity.test.mjs` (`conditionText`), `lab_context_browser.py` |

## Not changed, stated so it is not read as covered
- The `/api/compare` alignment and the fields it compares.
- `useSimulation` stream handling, cancel semantics, the server.
- Restart recovery of `RUNNING`, the Time Machine form switching that an earlier session already changed, Gemini, the graph.
