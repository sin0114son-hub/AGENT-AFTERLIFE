# Agent Afterlife — Kiro Usage Documentation

## Purpose
This document records actual Kiro operations performed during development.
No operation is claimed unless it was executed and verified.

---

## Verified Kiro Capabilities (This Session)

| Capability | Status | Evidence |
|---|---|---|
| Kiro Crew Dashboard | ACTIVE | Current session running |
| Persistent memory (memory.db) | AVAILABLE | File exists at C:\Users\micby\.kiro\crew\memory.db |
| Subagent spawn | AVAILABLE | kirocrew-core::spawn_run loaded |
| Cron scheduling | AVAILABLE | kirocrew-cron tools available |
| File editing tools | ACTIVE | Used this session |
| Web search | ACTIVE | Used this session for competitor research |
| PowerShell execution | ACTIVE | Used for environment audit |

---

## Skills Available (Relevant to This Project)

| Skill | Relevance |
|---|---|
| `security-conductor` | Multi-agent security review orchestration |
| `security-audit` | Vulnerability review workflow |
| `frontend-design-direction` | UI design system |
| `living-ui` | Interactive UI component building |
| `web-preview` | Local dev server preview in dashboard |
| `artifact-deploy` | Public HTTPS deployment (AWS) |
| `team-lead` | Multi-agent task coordination |
| `pipeline-conductor` | CI/CD workflow |

---

## Kiro Operations Log

### 2026-11-11: Phase 0 — Environment Audit
- **Operation:** PowerShell commands to verify Node.js, Python, Git, npm, Docker, gh CLI
- **Result:** All core tools verified; gh CLI absent; PowerShell execution policy issue documented
- **Files created:** None (audit only)

### 2026-11-11: Phase 1 — Project Initialization
- **Operation:** Created project documents (PROJECT_STATE.md, PRD.md, THREAT_MODEL.md, DECISIONS.md, TEST_BASELINE.md, CHANGELOG.md, NEXT_TASK.md)
- **Tools used:** `fs_write` (built-in file tool)

### 2026-11-11: Phase 1 Deep Review — Architecture Hardening
- **Operation:** Read all existing docs, ran competitor research via web_search, produced hardened specifications
- **Tools used:** `read_file`, `remote_web_search`, `fs_write`, `str_replace`
- **Files created:** ATTACK_TAXONOMY.md, DEFENSE_ARCHITECTURE.md, ARCHITECTURE.md, API_CONTRACT.md, UX_SPEC.md, SECURITY_INVARIANTS.md, TIME_MACHINE_SPEC.md, EDGE_CASES.md, TEST_STRATEGY.md, INNOVATION_REVIEW.md, KIRO_USAGE.md

---

## Planned Kiro Operations (Not Yet Executed)

| Operation | Phase | Tool/Skill |
|---|---|---|
| Scaffold Next.js project | Phase 5 | `execute_pwsh` (cmd /c npx) |
| Run backend tests | Phase 6 | `execute_pwsh` (cmd /c python -m pytest) |
| Preview frontend in dashboard | Phase 5 | `web-preview` skill |
| Deploy public demo | Phase 7 | `artifact-deploy` skill |
| Create GitHub repository | Phase 5 | Manual (gh CLI not installed) |

---

## Kiro Steering Files (Planned)

```
C:\AgentAfterlife\.kiro\
├── steering\
│   ├── project.md          # Project context for all agents
│   └── security-rules.md   # Security invariants as agent rules
└── specs\
    └── backend-scaffold.md # Implementation spec for Phase 5
```

These will be created at Phase 5 start and verified by running a controlled task.


## 2026-11-12 Codex continuation
This continuation used Codex, PowerShell, Git, pytest, npm, Node tests and Playwright; it did not use Kiro, Kiro agents or Ralph. Skills read: ponytail, graphify, webapp-testing. Two implementation/verification iterations are recorded in TEST_BASELINE.md.

## 2026-11-24 Kiro CLI session: input-policy-matrix
Done in one Kiro CLI session with its file, PowerShell and web-fetch tools: read the repository and uncommitted changes, wrote `.kiro/specs/input-policy-matrix/{requirements,design,tasks}.md` before the code, implemented the four stages, ran the checks listed in `tasks.md`, and fetched Google's pricing, rate-limit and terms pages. Sub-agents, hooks, steering files and scheduled tasks were not used. The Spec files record what was run; numbers in them come from those runs. The real Gemini call was not made (see `docs/GEMINI_OPERATIONS.md`).

## 2026-11-25 Kiro CLI session: run-completion-and-comparability
Done in one Kiro CLI session with its file, PowerShell and web-search tools: read the working copy and its uncommitted changes, saved a copy of the pre-state outside the repo, reproduced both defects on a throwaway database, wrote .kiro/specs/run-completion-and-comparability/{bugfix,design,tasks}.md before the code, implemented the fix, ran the checks listed in that 	asks.md, and checked 8 deliberate breaks of the new logic against the new tests. The Spec was written by hand in the Bugfix Spec layout; the Kiro IDE Spec UI and its Correctness panel were not used. Sub-agents, hooks, steering files and scheduled tasks were not used. No Gemini call, no commit, no push.

## 2026-11-25 Kiro CLI session: attack-lab-context-and-compare-clarity
Done in one Kiro CLI session with its file, PowerShell and web-search tools: read the working copy and the Attack Lab redesign made after the previous task, saved a copy of the pre-state outside the repo, read the Next.js docs for navigation state, reproduced the three problems in a browser before changing anything, wrote .kiro/specs/attack-lab-context-and-compare-clarity/{bugfix,design,tasks}.md first, implemented the fix, and ran the checks listed in that 	asks.md. The Spec was written by hand in the Bugfix layout; the Kiro IDE Spec UI was not used. Sub-agents, hooks, steering files and scheduled tasks were not used. One empty stray file created by a wrong relative path was removed at once (it was not in the pre-state list). No Gemini call, no commit, no push.
