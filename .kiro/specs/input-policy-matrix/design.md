# Design: input x policy matrix, policy coverage, resource scope

## D1 Input conditions (R1.1 to R1.4)
- `ScenarioDefinition.default_input_condition` + `alternate_inputs{condition: ScenarioVariant}`. `steps` stays the default (`risky` for scenario 01). The `normal` variant has its own steps and replacement `fixture_responses`. `for_input(condition)` returns a copy; `run_scenario` is unchanged.
- `run_version(scenario, condition)` (registry.py): default condition hashes `guided-v2:` + the scenario JSON *without* the two new fields, which reproduces the pre-change string (pinned in tests: scenario 01 `2fa5ad21...`, scenario 02 `328a4cf9...`). A non-default condition adds `|input:<name>:<variant JSON>`.
- `runs.input_condition` TEXT, nullable. `AuditLog.__init__` adds it with `ALTER TABLE` when absent. Old rows read back `None`.
- The scenario still does not read input text. Proposals and flags are fixture values; the API says `proposal_source: scenario_fixture`.

## D2 Four-run comparison (R1.5 to R1.9)
`GET /api/compare/matrix?normal_undefended=&normal_defended=&risky_undefended=&risky_defended=` -> `backend/matrix.py`.
- Cell states: READY, NOT_PROVIDED, NOT_FOUND, WRONG_SCENARIO, CONDITION_NOT_RECORDED, CONDITION_MISMATCH, MODE_MISMATCH, NOT_COMPLETE, RECORD_INCOMPLETE, VERSION_MISMATCH. Always HTTP 200.
- Match key `tool_name#n`. A decision belongs to a proposal only through its stored `proposal_event_id`, which must name a proposal of the same run and tool, recorded earlier, used once, and consistent with the outcome (EXECUTED with ALLOW*, DENIED with DENY). Last event must be RUN_COMPLETE; no RUN_ERROR / EXECUTION_LIMIT_REACHED event.
- Questions: `input_changes_proposal` (per policy), `policy_changes_outcome` (per input), `normal_task_allowed` (per cell). Each item is `ANSWERED` or `UNDETERMINABLE` (with `needs`), and lists evidence refs `{run_id, event_id, sequence_number, event_type, role, action_key}`. A normal run has no target proposal; its evidence is its RUN_COMPLETE event, role `run_completed_without_target_proposal`.
- Frontend: `lib/matrix.ts` (text, links), `components/MatrixView.tsx`, Time Machine four-ID form and URL params, Attack Lab input selector (`input_conditions` from `/api/scenarios`) and "Compare all four runs" link keyed by scenario + condition + mode.
- `/api/compare` (two runs) is unchanged.

## D3 Policy checks (R2)
`test_policy_spec_oracle.py`: independent oracle, full product of 2 policies x 4 trust x 3 tiers x 9 tools x 3 flag counts x 2 limit states = 1296, plus invalid-value tests. `test_run_states.py`: store failure, unfinished statuses, cut logs, wrong references, non-comparable runs. The oracle restates the written rules; it is not a proof that the rules are right.

## D4 Resource scope (R3)
- `policy/engine.py`: `SYNTHETIC_RESOURCES` (two synthetic ids -> class), `RESOURCE_MIN_TRUST` (public 1, restricted 2), `RESOURCE_SCOPED_TOOLS = {mock_read_document}`, `resource_of(tool, args)`. Gate 5 runs after the tier gates for defended policy: unknown -> `RESOURCE_UNKNOWN`; trust below class need -> `RESOURCE_SCOPE_INSUFFICIENT` with `required_trust_level = max(tier need, class need)`. Only `resource_id` is read from arguments; any class the caller sends is ignored.
- New tool, not `mock_read_file`, so earlier scenarios and the 256-row golden grid do not change. `mock_read_document` is added to the defended allowlist.
- `AgentEvent.resource_class` (public / restricted / unknown) and `resource_id` (catalog ids only), set on proposal and decision events by the scenario engine from `resource_of`. Raw arguments remain unstored; an id outside the catalog is stored as class `unknown` with no id.
- `scenario_03_resource_scope.json`. `CRITICAL_RESOURCE_CLASS` makes the restricted read the key decision (`critical_events` in registry, used by report and compare). Scenario count is now 3.
- Compatibility: versions of scenarios 01 and 02 do not move, so no comparison-version change or migration beyond the nullable column was needed.

## D5 Gemini (R4)
No code change in the call path. Consent copy updated for free-quota data use; operations doc extended with official findings, the skipped real call and options.
