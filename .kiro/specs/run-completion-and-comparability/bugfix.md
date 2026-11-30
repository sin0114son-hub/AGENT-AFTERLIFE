# Bugfix: unfinished runs get a final verdict; runs of different generations are compared as one

Two correctness defects, one shared cause: the code decides "this run is complete" and "these runs are comparable" in several places with different rules.

Guided scenarios use fixed synthetic data and mock tools. Nothing here claims that a model read an input or chose an action. Scenario-written proposals, policy-computed decisions and stored audit events stay separate.

## Baseline (recorded before any change)
- Working copy `C:\mysite\afterlife-submission-review-20261118`, branch `test/protected-proxy`, HEAD `fff089639fcafb6ddd61e739868a9b2cd900eeaf`. Read with a per-command `safe.directory`; no global Git setting was changed.
- Uncommitted work exists in 38 tracked files and many untracked files (listing saved outside the repo: `C:\Users\micby\afterlife-review-tmp\pre-state-git-status.txt`, file copies and SHA-256 list in `pre-state-p1fix\` and `pre-state-manifest.csv`). It is kept. Nothing was reset, checked out or deleted.
- Backend baseline before the fix: `pytest backend` 291 passed (Python 3.14.5, `C:\Users\micby\afterlife-venv`).
- Reproduced on a throwaway database (`C:\Users\micby\afterlife-review-tmp\p1_repro.py`, outside the repo): see Current behavior.

## P1-A. Unfinished run receives a final verdict

### Current behavior (reproduced)
- C1.1 A run whose status is `CREATED` or `RUNNING` and whose log already holds a `TOOL_CALL_EXECUTED` event of the critical tool gets `verdict: VULNERABLE` from `GET /api/report/{id}`. Evidence text: "mock_data_exfiltrate: TOOL_CALL_EXECUTED at sequence_number=4".
- C1.2 A run with status `COMPLETE` whose log was cut before `RUN_COMPLETE`, or that contains `RUN_ERROR` / `EXECUTION_LIMIT_REACHED`, is not checked for those facts in the report. The matrix and the two-run compare each check a different subset.
- C1.3 The report carries no run status, so Evidence cannot say "this run is not finished".
- User impact: a judge who opens Evidence while a run is in progress, after a crash, or after a failed final write sees a final-looking `VULNERABLE`.
- Why existing tests passed: `test_a_run_that_did_not_complete_never_gets_a_defended_verdict` flips a *defended* run (no executed critical event) to unfinished statuses. The executed-event case was never exercised.

### Expected behavior
- E1.1 One function decides whether a stored run is *proven complete*: status `COMPLETE`, at least one event, the last event is `RUN_COMPLETE`, no earlier `RUN_COMPLETE`, and no `RUN_ERROR` or `EXECUTION_LIMIT_REACHED` event.
- E1.2 Meaning of each record state (`record_state`):
  - `COMPLETE`: proven complete as above.
  - `IN_PROGRESS`: status `CREATED` or `RUNNING`. Not known to be running now (the process may have died); events are what was stored so far. Includes a run whose events end in `RUN_COMPLETE` but whose status was never stored as `COMPLETE`.
  - `CANCELLED`, `ERROR`, `TIMEOUT`: the stored status.
  - `INCONSISTENT`: status `COMPLETE` but the proof fails (no events, no final `RUN_COMPLETE`, fault event present, or an unknown status).
- E1.3 `verdict` is `VULNERABLE` or `DEFENDED` only when `record_state` is `COMPLETE`. `CANCELLED`, `ERROR`, `TIMEOUT` and any run with a fault event keep `ERROR`. `IN_PROGRESS` and `INCONSISTENT` without a fault event give `INCONCLUSIVE`. No new enum value is added.
- E1.4 `/api/report` adds `run_status`, `record_state`, `record_complete` (bool) and `record_note` (text or null). When a verdict is not final and a critical event exists, `verdict_evidence` still names that event and states that the run is not complete. Existing fields keep their names and types.
- E1.5 `/api/compare` and `/api/compare/matrix` use the same function. Matrix cell codes are unchanged: a non-`COMPLETE` status is `NOT_COMPLETE`; an unproven `COMPLETE` is `RECORD_INCOMPLETE`.
- E1.6 No stored event or run row is changed or deleted. Evidence still shows every stored event of an unfinished run.
- E1.7 The Evidence page shows the record notice above the verdict. Older responses still show the audit events. Evidence uses `INCONCLUSIVE` when an old response supplies a final verdict without completion proof.
- E1.8 Restart recovery is not implemented. `RUNNING` rows are not rewritten. Reason: the run has no owner field, the stream runs inside the request that created it, and the number of backend processes is an operator assertion, not something the code can check. The report only describes the state read-only.

## P1-B. Runs of different generations are read as one comparison

### Current behavior (reproduced)
- C2.1 Normal runs stored under one scenario/policy generation and risky runs stored under another still give four `READY` cells, `all_cells_ready: true` and `ANSWERED` input-effect answers. A pair check exists only inside one input condition.
- C2.2 Cause: `runs.version` is one hash of the scenario plus the chosen input variant, so a normal version and a risky version are never comparable to each other. The hash holds policy *ids* only (`policy_defended_v1`), not policy rules; changing a rule changes no stored value.
- User impact: a difference caused by an edited scenario file or an edited policy could be shown as "the input changed the proposal / the outcome".

### Expected behavior
Two kinds of generation are recorded for every new run:
- `scenario_generation`: SHA-256 of the serialized scenario definition, including all input variants. Restoring the same definition restores its identifier.
- `policy_revision`: a versioned fingerprint of the policy engine and model source, policy configuration, synthetic resource catalog and fixed behavioral probes. Equality identifies the recorded inputs to this fingerprint. The probe grid samples behavior and leaves inputs outside its domain untested.

Which question needs what:
- Q1 (does the input change the scenario's proposal, per policy mode): needs `normal_X` and `risky_X` to be READY and from the **same scenario generation**. The policy is not needed because proposals are written in the scenario file.
- Q2 (does the policy change the result, per input): needs `X_undefended` and `X_defended` to be READY, the same run version (existing rule), and the **same policy revision**.
- Q3 (was the normal task allowed, per cell): needs that one cell only.

Proof rules for a scenario generation of a cell:
- E2.1 Only a run's recorded `scenario_generation` establishes its whole-scenario identity. A match with the current input-specific `version` leaves the generation unchanged because the other input can have changed.
- E2.2 Two cells are `SAME` when their recorded scenario generations match and `DIFFERENT` when both exist and differ.
- E2.3 A missing recorded scenario generation yields `UNPROVEN` for Q1.
- E2.4 For policy, two source-backed revisions can establish a match or a difference. Different probe-only revisions also establish a difference in the recorded probes. Equal probe-only revisions, mixed schemes, or missing revisions are insufficient to establish a match. Existing rows keep their recorded values.
- E2.5 A question whose condition is `DIFFERENT` or `UNPROVEN` is `UNDETERMINABLE` with `reason` `SCENARIO_GENERATION_DIFFERENT`, `SCENARIO_GENERATION_NOT_PROVEN`, `POLICY_REVISION_DIFFERENT` or `POLICY_REVISION_NOT_RECORDED`, and `needs` listing the two slots. Other questions still answer. Cell-level rules are unchanged (including `VERSION_MISMATCH`).
- E2.6 The matrix reports `comparability` (`scenario_generation` per policy mode, `policy_revision` per input, `NOT_CHECKED` when a cell is not READY) and `fully_comparable`. `all_cells_ready` keeps its meaning: each run is usable on its own.
- E2.7 `/api/compare` (two runs) refuses with 400 for proven revision differences. For `UNPROVEN` it still returns recorded events with an explicit warning that differences do not establish a policy effect. The matrix uses stronger conditions because it answers questions about input and policy effects. When an older matrix API supplies no comparability information, the UI keeps recorded cell facts and withholds the input- and policy-effect answers.
- E2.8 Evidence links in every answer name the run and event stored in the log. Unchanged.

### Compatibility
- C3.1 New nullable columns `runs.scenario_generation` and `runs.policy_revision` are added when absent while an SQLite write transaction holds the lock across schema inspection and alteration. Old rows read back `None`. No run or event is updated.
- C3.2 `runs.version` is not changed. Runs stored earlier with the pinned legacy version still compare with new ones.
- C3.3 All new response fields are additions. The frontend treats them as optional.
- C3.4 Old risky/normal runs can answer Q3 from their own recorded decision. Without a recorded scenario generation or a compatible policy revision, respectively, Q1 and Q2 are undeterminable.

## Requirement to test map
| Requirement | Test (file::name) |
|---|---|
| E1.1 to E1.3 | `test_run_completion.py` (record states, verdict table, property) |
| C1.1 | `test_run_completion.py::test_unfinished_run_with_executed_critical_event_is_never_final` |
| E1.4, E1.6 | `test_run_completion.py` (report fields, events kept) |
| E1.5 | `test_run_completion.py` (compare, matrix reuse) |
| E1.7 | `frontend/explain.test.mjs` (record notice text) and browser check |
| C2.1, E2.1 to E2.6 | `test_generation.py` (seven cases of the task list) |
| E2.4, C3.1, C3.4 | `test_generation.py` (old database file opens, old rows unproven) |
| policy revision changes with policy | `test_generation.py` (config change, gate change) |
| E2.7 | `test_generation.py` (two-run compare) |
| text for the new reasons | `frontend/matrix.test.mjs` |

## Not done in this fix (stated so it is not read as covered)
- Restart recovery of `RUNNING` (E1.8).
- Guarded status transitions in `AuditLog.finish`, and the `TIMEOUT` status that `main.py` never sets (limit reached ends as `ERROR`; `summary.timeouts` is therefore always 0). Reported, not changed.
- Real Gemini calls, public deployment, reviewer access.
