# Tasks: input x policy matrix, policy coverage, resource scope, Gemini connection check

A box is checked only after the named command ran on the final source, 2026-11-24, Windows, Python 3.14.5 (`C:\Users\micby\afterlife-venv`, pinned `backend/requirements.txt`), Node 24.21.0, Edge channel for Playwright (`C:\mysite\afterlife-kiro-venv`). Pytest uses `--basetemp` under the user folder (default temp gave PermissionError). Test databases are temp SQLite files. No Docker, no real key, no network call to Google.

- [x] 0. Baseline on the untouched working copy: backend 177 passed. Legacy version hashes recorded (see design D1).
- [x] 1. Stage 1: four-run comparison (R1.1 to R1.10)
  - [x] 1.1 models, fixture `alternate_inputs.normal`, `run_version`, `input_condition` column + migration, `/api/run`, `/api/scenarios`, `/api/run/{id}`
  - [x] 1.2 `backend/matrix.py`, `GET /api/compare/matrix`
  - [x] 1.3 `backend/tests/test_input_matrix.py` (26 tests: four conditions vs scenario file, results by policy rules, evidence refs equal stored events, unusable cells, old DB migration, two-run compare)
  - [x] 1.4 Frontend: types, api, `lib/matrix.ts`, `MatrixView`, Time Machine, Attack Lab, CSS. `frontend/matrix.test.mjs` (6 tests)
  - [x] 1.5 `frontend/tests/input_matrix_browser.py`: 33 checks at 1280x800 and 320, axe wcag2a/2aa/21aa/best-practice, keyboard reach of evidence links, evidence row focus, unknown run, two-run compare
  - Found and fixed by the browser run: visually hidden text inside a scroll table widened the page at 320 px (`.scroll-table { position: relative }`); evidence links stacked one per line.
- [x] 2. Stage 2: policy and run states (R2.x)
  - [x] 2.1 `test_policy_spec_oracle.py` (1296 enumerated combinations + invalid values; mutation check: changing `ALLOW_WITH_FLAG` to `ALLOW` in the engine made it fail, then restored)
  - [x] 2.2 `test_run_states.py` (store failure midway, final status not storable, unfinished statuses, cut log, six wrong-reference cases, contradicting outcome, missing reference, non-comparable runs)
  - Existing tests read first: `test_policy.py` (single cases), golden grid (256 rows recorded from the engine, so not independent), `test_guided_decisions.py`, `test_timeout_and_disconnect.py`.
- [x] 3. Stage 3: resource scope (R3.x)
  - [x] 3.1 engine gate, catalog, event fields, scenario 03, registry/report key decision
  - [x] 3.2 `test_resource_scope.py` (48 tests); three earlier assertions updated on purpose: scenario count 2 -> 3, defended allowlist pin, registry set
  - [x] 3.3 UI: Resource column in Evidence, resource row in Attack Lab details, reason texts. `explain.test.mjs` +1
  - [x] 3.4 `frontend/tests/resource_scope_browser.py`: 31 checks at 1280 and 320
- [x] 4. Stage 4: Gemini (R4.1 to R4.4)
  - [x] 4.1 `test_gemini_live.py` rerun: 77 passed on `httpx.MockTransport`
  - [x] 4.2 Consent copy updated for free-quota data use; test pinned
  - [x] 4.3 Official pages read; findings in `docs/GEMINI_OPERATIONS.md`
  - [ ] 4.4 Real call (R4.5): **not done**, blockers listed in `docs/GEMINI_OPERATIONS.md` (no key or live settings in the environment, free-tier handling for a key not confirmable, no durable ledger)
- [x] 5. Final run on the final source
  - Backend `pytest`: 287 passed (baseline 177; +110 new/changed).
  - Node: 41 passed. `tsc` 0, `eslint` 0, `next build` 0.
  - Browser (Edge): input_matrix 33 PASS / 0 FAIL, resource_scope 31/0, guided_evidence 140/0, scenario02_graph 61/0. `expansion_browser`, `cancel_boundary`, `proxy_stream`, `protected_proxy` exit 0 (they print results, not PASS lines). The last three do not accept a browser channel and need Playwright's bundled Chromium, which is not installed here; they were run through `C:\Users\micby\afterlife-tmp\run_with_edge.py` (outside the repo) that sets `channel='msedge'`.
  - `scenario02_graph_browser.py` had a positional `INSERT INTO runs` for the old 7-column table; changed to named columns (test fix, not a product problem).

## Not verified
- Real screen reader; Vercel -> Render path; any real Google response, tier or quota; the Hallmark audit tools were not rerun.
- Legacy run rows with a risky condition are not auto-labelled risky; they show 기록 없음 and are left out of the four-run view.
- Guided proposals are not stored as "fixture" on each event; the API states it for the run type.
