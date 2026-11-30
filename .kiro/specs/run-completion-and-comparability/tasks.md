# Tasks: completion rule and comparability

## Kiro session record

A box is checked only after the named command ran on the final source (2026-11-2x, Windows, Python 3.14.5 in `C:\Users\micby\afterlife-venv`, Node 24.21.0, Edge channel for Playwright from `C:\mysite\afterlife-kiro-venv`). Pytest used `-p no:cacheprovider` and a `--basetemp` under the user folder. All databases were temporary files; no Docker, no Gemini key, no network call to Google.

How the Spec was made: written by hand as `bugfix.md` / `design.md` / `tasks.md` in one Kiro CLI session, following the Bugfix Spec layout (current / expected / unchanged behavior). The Kiro IDE Spec UI and its Correctness (property-based testing) panel were not used.

- [x] 0. Preserve and baseline: pre-state copy and SHA-256 list outside the repo, `git status` saved, backend baseline 291 passed
- [x] 1. Reproduce both defects on a throwaway database before any change (`afterlife-review-tmp\p1_repro.py`). P1-A: `RUNNING` and `CREATED` runs with an executed critical event gave `VULNERABLE`. P1-B: see the note under task 3.
- [x] 2. P1-A
  - [x] 2.1 `backend/run_state.py`; `report`, `compare` and `matrix._cell` use it
  - [x] 2.2 `backend/tests/test_run_completion.py` (30 tests: scenarios 01/02/03 x unfinished and ended statuses with an executed critical event, cut logs, contradicting records, compare, matrix, and a Hypothesis property over 80 generated runs)
  - [x] 2.3 Frontend: types, `recordNotice`, Evidence notice. `frontend/explain.test.mjs` +2 tests
- [x] 3. P1-B
  - [x] 3.1 `policy_revision()`, `scenario_generation()`, two nullable columns, recorded in `/api/run`
  - [x] 3.2 `matrix.py` relations and reasons, `comparability`, `fully_comparable`, two-run compare check
  - [x] 3.3 `backend/tests/test_generation.py` (18 tests: same generation, scenario file edited between runs, policy changed between runs, pair inside one input, runs without generation info, a database file with the old schema, unfinished run, two-run compare, fingerprint behavior, pinned policy revision)
  - [x] 3.4 Frontend: reason texts, `comparabilityNotice`, Time Machine note. `frontend/matrix.test.mjs` +2 tests
  - Note on the first reproduction: the throwaway script changed only the stored `version` of two runs. That reproduces the missing cross-condition check but is not a real generation change; the tests make the change the way it happens (a second server process on the same database after the scenario file or a policy setting changed).
- [x] 4. Regression on the final source
  - Backend `pytest backend`: **339 passed** (291 before; +30 +18).
  - Mutation check (copy of `backend/` outside the repo, `afterlife-review-tmp\mutate.py`): 8 deliberate breaks of the new logic (no completeness gate in the verdict, compare and matrix cell using status only, input question ignoring scenario generation, policy question ignoring revision, every cell assumed current, runs not given a policy revision, fingerprint ignoring configuration). All 8 made the new tests fail.
  - Node `node --test *.test.mjs`: 45 passed (41 before; +4). `tsc --noEmit` 0. `eslint` 0. `next build` 0.
- [x] 5. Browser, Edge, separate temp database
  - `afterlife-review-tmp\browser_p1.py`: 19 checks, 0 failed (unfinished run with executed event shows INCONCLUSIVE and a notice, every stored event listed, linked event row focused; cancelled run; complete run unchanged; four runs of one generation; stale normal runs make question 1 undeterminable while 2 and 3 answer; evidence link opens its run and event; two-run note for an unproven revision; unfinished run refused in two-run compare; 320 px no overflow; axe serious/critical none on Evidence and Time Machine).
  - Existing checks rerun: `input_matrix_browser` 33 PASS, `guided_evidence_browser` 140 PASS / 0 FAIL, `resource_scope_browser` 31 PASS, `scenario02_graph_browser` 61 PASS, `cancel_boundary` and `proxy_stream` exit 0 (through `run_with_edge.py`).
- [x] 6. This file, `CHANGELOG.md`, `docs/KIRO_USAGE.md` updated with what ran

## Not verified / not done
- Restart recovery of `RUNNING` is not implemented (bugfix.md E1.8). A `RUNNING` row is only described read-only.
- `AuditLog.finish` still updates unconditionally; `TIMEOUT` is never set by `main.py` (a reached limit ends as `ERROR`), so `summary.timeouts` is always 0. Not changed.
- At the end of the Kiro session the two Time Machine forms still shared parameters and results when switching.
- Real screen reader, Vercel to Render path, public deployment, reviewer access, any real Google/Gemini response.
- Runs stored before this fix have no `policy_revision`. Their policy question is undeterminable until they are run again. Two-run compare still accepts them and flags them.
- At the end of the Kiro session the recorded policy revision was the pinned probe digest. The probes covered the grid in design.md D2. Changes outside the grid did not move that digest.
- `frontend/tsconfig.tsbuildinfo` and `frontend/next-env.d.ts` are build outputs that `tsc` / `next build` rewrite; they were already modified before this work.

## Independent follow-up

- Verified the shared completion rule using temporary audit records with a critical execution event, including a last event whose status was never stored as complete. The report preserved events and withheld a final verdict. Both comparison paths excluded the unfinished record. No restart recovery or automatic status rewrite was added.
- Reproduced a Normal-only edit that left the Risky input version unchanged. The earlier code used that match to overwrite a recorded generation, and also inferred a generation for old records. Q1 now uses only the recorded whole-scenario generation. Proven mismatches and missing generation data leave Q1 undeterminable while independent questions can still answer.
- Reproduced a policy decision change for an actor outside the fixed probe grid. The probe digest stayed the same. In two fresh processes using distinct source copies, the new `v2:` revisions differed and restoring the source restored the identity. The pinned digest remains a regression test for covered decisions. Existing policy records are left untouched.
- Serialized SQLite schema inspection and column addition. An isolated reproduction of the old check-then-alter sequence produced a duplicate-column error. Four concurrent local openers and reopening preserved old records and events.
- Time Machine comparisons replace the other form's URL and result. Historical pair comparisons keep event links and state explicitly that an unverified revision prevents attributing a difference to policy mode. Legacy Evidence and matrix payloads retain audit facts while withholding unsupported final answers.
- Independent Windows verification on Python 3.12.14 and Node 24: 341 pytest tests, 47 Node tests, TypeScript, ESLint and Next production build passed. Gemini tests used an offline SDK mock. Checks ran in temporary source and DB copies. No live integration, deployment or production database was verified.
- Playwright with Edge passed the existing input-matrix and scenario 02 graph checks, plus follow-up checks for both comparison forms, old API responses, mixed metadata, incomplete records and original Evidence links. The initial follow-up used an ambiguous alert selector. After narrowing it to the comparison error, the suite passed.
