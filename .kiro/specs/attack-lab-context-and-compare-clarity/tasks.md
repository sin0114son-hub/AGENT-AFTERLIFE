# Tasks: Attack Lab context, comparison scope, target action status

A box is checked only after the named command ran on the final source (2026-11-25, Windows, Python 3.14.5 `C:\Users\micby\afterlife-venv`, Node 24.21.0, Edge channel for Playwright from `C:\mysite\afterlife-kiro-venv`). Databases were temporary files, servers used a separate frontend port; no Docker, no Gemini key, no operating credentials. Written by hand in one Kiro CLI session (Bugfix layout); the Kiro IDE Spec UI was not used.

- [x] 0. Preserve and baseline: 70 changed or untracked paths listed, 164 files copied with SHA-256 outside the repo, previous results recorded (backend 339, Node 45)
- [x] 1. Reproduce on the current source (`next build` of the redesigned Attack Lab). `afterlife-review-tmp\abc_flow.py before`: 7 failing checks (A2 no note, A6 settings reset to 02 while the result is 01, Normal not offered, A7 reload loses both, A8 direct URL ignores input/policy). `abc_bc.py before`: 14 failing checks (no summary, no scope text, no stored condition, no absence kinds). Logs and captures: `abc-before\`.
- [x] 2. A: `attack-lab/labState.ts`, `page.tsx` (settings in URL, shown run in URL, earlier-run label, restore from the stored run, completed map in session storage), `useSimulation.restore`
- [x] 3. B: `explain.ts` (`COMPARED_FIELDS`, `reasonDifferences`), Time Machine summary and first-difference scope text, link underline in the summary (axe `link-in-text-block` found by the existing guided_evidence check, fixed)
- [x] 4. C: `explain.ts` (`targetStatus`, `endProven`, `conditionText`), `RunConditions`, `DecisionCard.emptyKind`, Attack Lab, Evidence and Time Machine messages
- [x] 5. Tests
  - `frontend/labState.test.mjs` (6) and `frontend/compareClarity.test.mjs` (11): URL fallback and round trip, earlier-run rule, storage sanitising, four target kinds incl. scenario 03 and partial records, reason rows incl. scenario 02 shape, condition words. Node total 62 passed (45 before).
  - `frontend/tests/lab_context_browser.py` (kept in the repo): 44 checks, 0 failed. Home -> 02 -> 01 -> opposite -> Time Machine -> Evidence -> Back -> Normal; reload; direct and invalid URL; Back that loads the page fresh; unfinished stored run; cancel; scenario 02 reason row links to the exact `#2` events; Normal, Risky, unrecorded and fixed conditions; not proposed, proposed without a decision, unfinished; 320 px overflow and axe; keyboard (Tab to the reason link, Enter to the Evidence row, Normal with Enter).
- [x] 6. Regression on the final source
  - `tsc --noEmit` 0, `eslint` 0, `next build` 0, Node 62 passed, backend `pytest backend` 341 passed (no backend file was changed by this work; the baseline moved from 339 to 341 through tests added elsewhere).
  - Browser: input_matrix 34 PASS, guided_evidence 141 PASS, resource_scope 31 PASS, lab_context 44 PASS; cancel_boundary, proxy_stream, expansion_browser, protected_proxy exit 0 (through `run_with_edge.py`).
- [ ] 7. `frontend/tests/scenario02_graph_browser.py` **not passing, not caused by this work**: it waits for `.graph-frame button.graph-node`, the React Flow graph. The redesigned Attack Lab (before this task: `pre-state-abc` copy, `page.tsx` has 0 mentions of the graph, `RunRecord.tsx` present) has no graph. The test needs to be rewritten for `RunRecord`; it was not changed here.

## Not verified / not done
- Real screen reader; Vercel to Render path; public deployment; reviewer access; any real Gemini response.
- Restart recovery of `RUNNING`; `AuditLog.finish` guard; the never-set `TIMEOUT` status (unchanged from the earlier spec).
- Session storage of the completed-run map is per tab and is not shared; a map entry whose run was removed from the server shows the existing "no run found" message in Time Machine.
- The Time Machine summary reads two run records and the scenario list after the comparison loads; until they arrive it says it is reading them. A failed read says "could not be checked", it does not guess.
