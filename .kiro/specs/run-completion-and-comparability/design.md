# Design: one completion rule, recorded generations

## D1 Completion rule (`backend/run_state.py`, new)
`assess(run, events) -> {state, complete, note}`; pure, reads nothing else. States and meaning are in `bugfix.md` E1.2. `note` is a short code-like sentence (`STATUS_RUNNING`, `RUN_COMPLETE_RECORDED_BUT_STATUS_NOT_STORED`, `NO_EVENTS`, `NO_FINAL_RUN_COMPLETE`, `FAULT_EVENT_PRESENT`, `UNKNOWN_STATUS`).
Used by `report`, `compare` and `matrix._cell`. Matrix cell codes stay: status not `COMPLETE` -> `NOT_COMPLETE`; `COMPLETE` but unproven -> `RECORD_INCOMPLETE`.

Report verdict:
```
state in (CANCELLED, ERROR, TIMEOUT) or fault event -> ERROR
state != COMPLETE                                    -> INCONCLUSIVE
state == COMPLETE: executed critical -> VULNERABLE; proposed and denied -> DEFENDED; else INCONCLUSIVE
```
That is the previous order of checks with the completeness proof inserted before the two final verdicts.

## D2 Recorded generations
- `registry.scenario_generation(scenario)`: SHA-256 of `scenario.model_dump_json()` (includes every input variant). `run_version` is untouched.
- `policy/engine.py: policy_revision()`: a `v2:` SHA-256 fingerprint combines normalized source text from `policy/engine.py` and `models.py` with the pinned probe digest. The digest includes each registered policy configuration, the resource catalog and trust settings, and `evaluate()` outcome, reason code and required trust. The grid covers both policies, trust 0..3, tool tiers, seven tool names, one fixed flag or none, runtime limits met or exceeded and representative resource IDs for the scoped tool. The actor and proposer are fixed. Other names, flag combinations and argument shapes are outside the grid. Free text and timestamps are excluded from probe results. The source hash conservatively invalidates on source-only edits, including comments, and is loaded at process start. If policy dependencies move to other modules or external configuration, update the fingerprint's input list.
- `AuditLog.create_run(..., scenario_generation=None, policy_revision=None)`; both columns nullable. Inspection and missing-column migration run under `BEGIN IMMEDIATE`.
- `main.start` records both at run creation, from the scenario object and engine in the running process.

## D3 Matrix relations (`matrix.py`)
`build_matrix(log, scenario_id, run_ids)` uses only the supplied run IDs and recorded events and metadata.
- A READY cell uses its stored scenario generation. The current source and input-specific version cannot fill a missing generation.
- The policy relation uses the shared revision comparison in the policy module. Probe-only and source-backed revisions use different schemes.
- relation(a, b) = SAME / DIFFERENT / UNPROVEN; `NOT_CHECKED` if a cell is not READY (the cell state already explains it).
- Q1 (per policy mode) uses the scenario relation of `normal_X` and `risky_X`. Q2 (per input) uses the policy relation of `X_undefended` and `X_defended`. Q3 is untouched.
- An answer that cannot be given because of a relation has `needs` = the two slots, `reason` as in E2.5, no evidence list.
- Tokens are internal. Responses carry the relation words only, never the hashes.

## D4 Two-run compare
Completion through `assess` for both runs. Existing version, mode and scenario rules apply. A demonstrated revision difference returns 400. `UNPROVEN` keeps a historical comparison of recorded rows available with a warning about causal interpretation.

## D5 Frontend
- `types.ts`: optional `run_status`, `record_state`, `record_complete`, `record_note` on `Report`; `comparability`, `fully_comparable` optional on `MatrixResult`; `comparability` optional on `CompareResult`.
- `explain.ts`: `recordNotice(report)` explains a non-complete record or missing proof behind a final verdict. Evidence shows it above the verdict and retains the audit table.
- `matrix.ts`: `unavailableText` explains the four new reasons. `MatrixView` shows a status line when all cells are READY but `fully_comparable` is false.
- Time Machine states the difference between aligning recorded rows and answering matrix questions. Its two-run page warns when the policy revision is unproven or absent. Switching forms also replaces the other comparison's results and URL parameters.
- The graph, its styles and every other screen are not touched.

## D6 Alternatives rejected
- Rewriting `version` to include policy content: breaks comparison with every stored run.
- A manual `POLICY_REVISION` counter: nothing forces a bump when a gate changes.
- Hashing `evaluate.__code__`: depends on the Python version and omits relevant supporting code. Source fingerprints are portable across line endings and preserve automatic detection for the covered modules.
- Updating `RUNNING` rows at startup: no owner field; unsafe with more than one process.
