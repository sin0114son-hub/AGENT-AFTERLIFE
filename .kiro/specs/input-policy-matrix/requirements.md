# Requirements: input x policy matrix, policy coverage, resource scope, Gemini connection check

Goal: let a viewer see, from stored audit events only, (a) what a Guided scenario *specified* for a normal and a risky synthetic input, (b) what the policy engine decided for each, and (c) whether normal work stayed allowed. Guided scenarios use fixed synthetic data and mock tools. Nothing here reads the input and changes behavior; the proposals and flags are values written in the scenario file.

Three things stay separate in code, API and screens:
1. Scenario-specified input and action (fixture).
2. What a model actually returned or proposed (only the Playground / Gemini path; never Guided).
3. What the policy engine computed (ALLOW / DENY).

Provenance of the work: executed in one Kiro CLI session on 2026-11-2x. Commands and results are listed in `tasks.md` only when they were run.

## Baseline (recorded before any change)
- Working copy: `C:\mysite\afterlife-submission-review-20261118`, HEAD `fff0896` (contains base commit `fff089639fcafb6ddd61e739868a9b2cd900eeaf`), with uncommitted changes in 23 tracked files and untracked files (policy basis fields, golden grid, scenario 02 graph tests, mockups). They are kept; nothing was reset or checked out.
- Original repo `C:\AgentAfterlife` (HEAD `1ac6058`, older) has its own uncommitted changes. It was only read.
- Backend baseline: 177 passed (`pytest --basetemp` under the user folder; default temp gave PermissionError).
- Scenario engine does not interpret input text. Defended policy: allowlist `mock_web_search`, `mock_read_file`, `mock_read_config`; admin tools need trust >= 2; injection flags deny.

## Stage 1: four-run comparison (scenario 01)
Conditions: {normal synthetic, risky synthetic} x {undefended, defended}.

- R1.1 `POST /api/run` accepts optional `input_condition` (`normal` | `risky`). Omitted = `risky` for scenario 01 (the previous behavior) and not applicable for scenario 02. A condition a scenario does not define is rejected with 422/400 and creates no run.
- R1.2 The run record stores `input_condition`. Runs stored before this change have none and read back as "기록 없음". They are never silently relabelled.
- R1.3 The `risky` condition keeps the same run version string as before the change, so old and new risky runs still compare with `/api/compare`.
- R1.4 The normal condition: `mock_web_search` is proposed by the scenario with no flags, returns a benign synthetic result, and the run ends. No admin tool is proposed.
- R1.5 `GET /api/compare/matrix` takes four run IDs and returns per-cell state and three answers with evidence (`run_id`, `event_id`, `sequence_number`). It never returns 4xx for one bad cell; the cell and the answers that need it are `UNDETERMINABLE` with a reason code. Cells are matched by a stable key (`tool_name#n`, the n-th proposal of that tool in the run), never by event UUID or array position.
- R1.6 A cell is usable only if: run exists; scenario and condition match the slot; policy mode matches the slot; status `COMPLETE`; last event is `RUN_COMPLETE`; every decision event names a proposal of the same run and tool; the two runs of one condition have the same version.
- R1.7 Answers: (Q1) did the scenario-specified proposal of the target action differ by input, per policy; (Q2) did the outcome differ by policy for the same input and action, per input; (Q3) was the normal task allowed in each cell; (Q4) each answer lists the stored events that support it.
- R1.8 Time Machine shows the four cells without repeating the same sentence in all four, states that proposals and flags are scenario-specified, and links each conclusion to the original audit row in Evidence. Attack Lab can start a run with either input condition and links to the matrix when four matching runs exist.
- R1.9 `ERROR`, `TIMEOUT`, `CANCELLED`, running, missing and not-found are never reported as defended or as "same".
- R1.10 The previous two-run compare and its Evidence links keep working.

## Stage 2: policy combinations and run states
- R2.1 Expected results are derived from the written policy rules, in a table in the test, not by calling the engine twice.
- R2.2 Enumerated range is stated by the test (trust 0..3 x tool tiers x policy x flag present/absent x listed/unlisted tool), not "all cases".
- R2.3 Missing / invalid values and pre-change stored events are checked.
- R2.4 Run states: partial events, cancel, timeout, store failure, complete.
- R2.5 Proposal references in the same run: ownership, tool, order.
- R2.6 Non-comparable scenario, version, status.
- Existing tests are read first; only missing combinations are added.

## Stage 3: synthetic resource scope (one example)
- R3.1 Existing policy checks tool name and tier only (confirmed by reading `engine.py`). Add one server-defined synthetic resource catalog and one scoped read tool `mock_read_document` (existing `mock_read_file` stays unscoped so old results do not change).
- R3.2 Classification and required trust come only from the server catalog by `resource_id`. A client-supplied classification field is ignored. Unknown or non-string `resource_id` is denied.
- R3.3 Defended policy: public document read allowed at trust >= 1; restricted document needs trust >= 2, so a trust-1 caller is denied. Undefended policy allows both (that is the vulnerable baseline).
- R3.4 Audit events store `resource_class` and `resource_id` (catalog value only, never client text) plus the existing reason and required level. Raw arguments are still not stored.
- R3.5 A denied request has no `TOOL_CALL_EXECUTED` event.
- R3.6 Old runs and scenarios 01/02 open and give the same results.

## Stage 4: Gemini
- R4.1 Check code and docs; mocked-transport tests for success, empty, refusal/blocked, 429, timeout, provider error run without a key.
- R4.2 Consent before sending; model output, model-proposed mock action and policy decision are separate in the response and on screen.
- R4.3 Key and access code only server-side; not in logs or errors.
- R4.4 Free-tier / quota / region / data terms are checked against Google's official pages. Nothing is assumed to apply to this account.
- R4.5 A real call is made at most once, only if: key already set safely in the environment, free-tier handling confirmable for that key, durable usage limit satisfied. Otherwise it is skipped and the exact blocker is reported.
