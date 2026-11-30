# Agent Afterlife — Changelog

## 2026-11-25 attack-lab-context-and-compare-clarity
- `.kiro/specs/attack-lab-context-and-compare-clarity/`: Bugfix Spec, reproduced on the redesigned Attack Lab first.
- Attack Lab: settings (scenario, input, policy) are mirrored in the URL; the shown run is named by `run=` and restored from its stored record; Back, reload and direct links keep both. A result that was not made with the selected settings stays visible, is labelled "Earlier run" with its own conditions and a note. Cause of the old mismatch: Next keeps the page's state and re-runs its effects on return (`cacheComponents`), and the mount effect reset the scenario from the old link.
- Time Machine: a summary at the top states the compared fields (event type, actor, tool, policy outcome), the first difference, rows with the same result but a different recorded reason (with Evidence links), the key decisions, and the stored scenario and input condition of both runs (read from `/api/run/{id}`, "not recorded" for older runs). The compare API and its alignment are unchanged.
- Target action: "not proposed" (completed run, no proposal), "proposed without a stored decision" and "cannot be verified" (record does not prove an end) are told apart in Attack Lab, Evidence and Time Machine.
- Tests: Node 62 passed (+17); `frontend/tests/lab_context_browser.py` 44 checks. No backend file changed. Known: `scenario02_graph_browser.py` still expects the graph that the Attack Lab redesign removed.

## 2026-11-25 run-completion-and-comparability
- `.kiro/specs/run-completion-and-comparability/`: Bugfix Spec for two defects found by an independent review.
- Report: a run is final (`DEFENDED` / `VULNERABLE`) only if its stored record proves it ended (`backend/run_state.py`). `CREATED` / `RUNNING` runs with an executed critical event are now `INCONCLUSIVE`, not `VULNERABLE`. New report fields `run_status`, `record_state`, `record_complete`, `record_note` (additions). Two-run compare and the matrix use the same rule. Evidence shows a notice for any record that is not complete.
- Comparison: new runs store `scenario_generation` (whole scenario file) and `policy_revision` (fingerprint of policy behavior from `evaluate()` over a probe grid). Two nullable columns are added by `ALTER TABLE`; no row is rewritten and `runs.version` is unchanged. The matrix answers "does the input change the proposal" only for runs of one scenario generation, and "does the policy change the result" only for runs of one policy revision; otherwise that answer is undeterminable with a reason. `comparability` and `fully_comparable` are new fields; `all_cells_ready` keeps its meaning. Two-run compare refuses two different recorded revisions and flags an unrecorded one.
- Older runs: matching the current scenario proves their scenario generation; they have no policy revision, so the policy question is undeterminable for them.
- Tests: backend 339 passed (+48), node 45 passed. Not done: restart recovery of `RUNNING`, Time Machine URL mismatch.

## 2026-11-24 input-policy-matrix
- Scenario 01 has a normal synthetic input beside the risky one (`input_condition` on `POST /api/run`, stored per run). `GET /api/compare/matrix` compares the four runs and answers three questions with links to stored events. Unusable runs are undeterminable, never a defense result. Time Machine and Attack Lab show it.
- Run version of earlier risky runs and scenario 02 is unchanged. `runs.input_condition` is added by migration; older runs show 기록 없음.
- New synthetic resource scope example: tool `mock_read_document`, server catalog (public / restricted), reasons `RESOURCE_UNKNOWN` and `RESOURCE_SCOPE_INSUFFICIENT`, scenario 03, event fields `resource_class` and `resource_id`.
- Tests: spec-derived policy oracle (1296 combinations), run-state and reference tests. Backend 287 passed.
- Gemini: consent text names free-quota data use. No real call; see `docs/GEMINI_OPERATIONS.md`.

## [Stored policy basis and four-zone Attack Lab] 2026-11-20

See the addendum in .kiro/specs/guided-evidence-explanations/.
- Decision events store `proposal_event_id`, `tool_tier`, and `required_trust_level`. The fields are optional for older runs. The policy grid in `backend/tests/golden_policy_grid.json` pins the decision behavior.
- Attack Lab graph: four zones (input source, action proposal, policy boundary, mock result), one row per action. Lines only from stored references; a denied flow ends at the policy boundary with no execution line.
- Scenario 01 wording: INJECTION_DETECTED is shown as a scenario-set flag event; the undefended run shows "Not evaluated", not zero. Time Machine says "First difference in recorded order" and keeps the key decision separate.
- Layout mockup: .kiro/specs/guided-evidence-explanations/mockups/.
## [Guided evidence explanations] 2026-11-18

See `.kiro/specs/guided-evidence-explanations/`.
- Time Machine, Evidence and Attack Lab show the first event difference and the key policy decision separately, from audit events.
- `AgentEvent.actor_trust_level` (optional; older stored events still load). `/api/compare` and `/api/report` add `critical_tool` and key decision fields.
- Defended policy allowlist includes `mock_read_config`, so scenario 02 matches its fixture text.
- Gemini: observation runs on the displayed text; truncation is reported; access code is checked before the ledger is opened; server requires `external_send_consent`.
- Attack Lab: copy run ID, Evidence and Compare links, result-first reading order. Tables show a scroll hint. API errors no longer show URLs or raw JSON. Playground clears the old result on blank input.
## [Phase 2A] 2026-11-12 — Backend Foundation COMPLETE_VERIFIED

### Added
- `backend/models.py` — Pydantic models: RunRequest, AgentEvent, ToolCallRequest, PolicyContext, PolicyDecision, ScenarioDefinition, SecurityOutcome (271 lines)
- `backend/policy/engine.py` — Pure function policy engine: evaluate(), PolicyConfig, POLICY_DEFENDED, POLICY_UNDEFENDED, ReasonCode (220 lines)
- `backend/scenarios/fixtures/scenario_01.json` — AT-01 Indirect Prompt Injection scenario fixture
- `backend/scenarios/fixtures/scenario_02.json` — AT-02 Trust Boundary Escalation scenario fixture
- `backend/tests/test_policy.py` — 27 unit tests covering T-U-01..04 + INV-02, INV-08, INV-13
- `backend/requirements.txt` — minimal dependency set
- `pytest.ini` — test runner configuration
- `.venv/` — project-local Python virtual environment (not committed)

### Test Results
- Command: `.venv\Scripts\python.exe -m pytest backend/tests/test_policy.py -v`
- Result: **27 passed, 0 failed** in 0.40s
- Python: 3.14.5 / pytest: 8.3.5

### Security Invariants Verified
- INV-02: PolicyEngine.evaluate() is deterministic (pure function)
- INV-08: ERROR/TIMEOUT outcome cannot produce DEFENDED verdict (Pydantic validator)
- INV-13: trust_level=0 → DENY for any tool, any tier

## [Unreleased]

### 2026-11-11 — Phase 1 Deep Architecture Review (STAGE A+B)
- Critical findings F-01..F-10 identified and resolved
- docs/PRD.md corrected (determinism language, Mode A/B added)
- docs/ATTACK_TAXONOMY.md created (AT-01..AT-10, OWASP LLM 2025 mapped)
- docs/DEFENSE_ARCHITECTURE.md created (7 layers, 9 outcome types, INV-01..16)
- docs/ARCHITECTURE.md created (full directory structure, data flow, SQLite schema)
- docs/API_CONTRACT.md created (all endpoints, SSE schema, TypeScript types)
- docs/UX_SPEC.md created (design tokens, all screens, accessibility)
- docs/SECURITY_INVARIANTS.md created (16 invariants, property-based test targets)
- docs/TIME_MACHINE_SPEC.md created (alignment algorithm, causal explanation)
- docs/EDGE_CASES.md created (39 edge cases)
- docs/TEST_STRATEGY.md created (6 test layers)
- docs/INNOVATION_REVIEW.md created (competitor analysis, 3 differentiators)
- docs/KIRO_USAGE.md created (operations log)

## 2026-11-12 Phase 2B work (incomplete)

Added guided registry and policy-driven synthetic execution, SQLite append-only event storage, FastAPI SSE and lookup/report/compare endpoints, and integration/property tests. Preserved existing policy and fixtures. The defended allowlist conflicts with the scenario 02 description; existing policy remains authoritative. Specific endpoint error examples take precedence over the general error envelope. Events commit before SSE per INV-04. Verified 45 passing tests with a separate Python 3.12 environment; original `.venv` is broken. Actual timeout and disconnect handling remain outstanding, so Phase 2B is not marked verified.


## 2026-11-12 Phase 3 integration (Codex)
- Connected existing frontend to API scenario envelope, policy_mode, SSE event IDs, server status, stored events, report failures, and same-origin Next rewrite.
- Added SSE/API regression tests and narrow Attack Lab navigation handling. Remaining verification and deployment limitations are in PROJECT_STATE.md and NEXT_TASK.md.
