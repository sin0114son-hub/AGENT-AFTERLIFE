# Design: settings and shown run apart, comparison scope in words, three kinds of "no decision"

No backend change. No change to `/api/compare`, its alignment or its compared fields. Existing headings and the `key-relation` sentences stay.

## D1 Who owns what (Attack Lab)
| Thing | Owner | Where it lives | Restored from |
|---|---|---|---|
| Settings: scenario, input, policy | the page | React state, mirrored in the URL as `scenario`, `input`, `policy` (`history.replaceState`, no new entry) | the URL, checked against `/api/scenarios` |
| Shown run | the stored run | `run=<id>` in the URL, `sim.runId` in state | `GET /api/run/{id}`, `/events`, `/api/report/{id}` |
| Conditions of the shown run (`setup`) | the run | set by Start in this tab, or built from the stored record | never from the settings |
| Completed runs per trial (`scenario:input:policy`) | the tab | session storage `afterlife.attack-lab.completed.v1`, only runs whose report proved completion | `sanitizeCompleted` (keys and run ids are validated) |

Why the URL and not only React state: Next keeps this route's state when you leave it and runs its effects again when you return (`cacheComponents`, React `<Activity>`), and a Back to a page that was reloaded in between starts from nothing. The URL is the only thing both paths share. The mount effect applies the URL once per mount (`initialised` ref), so a return never overwrites what the reader chose.

## D2 Showing an earlier result
- `sameAsSettings(setup, settings)`: scenario and policy equal, and where the scenario offers inputs, the recorded input equal. A stored run whose input was not recorded never matches such a scenario.
- Not equal: the result stays, its meta line starts with "Earlier run", the run's own scenario, input and policy are named, and a note (`stale-run-note`) says the current settings have not been run.
- "Replay <other policy>" copies the shown run's scenario and input into the settings, then starts. It is not offered for a stored run whose input was not recorded (it could not honestly say "same input").
- Compare and matrix links use `completed[trialKey(setup)]`, so they name the runs of the shown run's own trials.
- A stored run named by `run=` that is not complete is shown with `recordNotice`, `Stored run did not complete (...)`, no compare, no replay.
- `useSimulation.restore(run, events)` loads a stored run; a stored `CREATED` / `RUNNING` is shown as `DISCONNECTED` (this tab is not receiving it).

## D3 First difference (Time Machine)
- `COMPARED_FIELDS` = "event type, actor, tool and policy outcome" (what `/api/compare` matches rows on).
- `reasonDifferences(aligned_steps)` = rows with `diff === SAME`, both events present, `policy_reason_code` different. It uses the same condition as the existing "Reasons differ" cell, now also shown at the top.
- Summary section (`compare-summary`): stored conditions, first difference in the compared fields, reason rows with Evidence links to the exact event of each run, key decisions (existing `relateFirstDifferenceToKeyDecision` text). The first-difference section repeats the compared fields and says reason codes are not compared.
- The policy-revision note that already exists stays. The summary words are neutral ("difference", not "policy effect").

## D4 Target action status
`targetStatus` (explain.ts), in this order:
1. an allow or deny event of the target exists (`key`) -> `decided`
2. no tool name, or the record is not proven complete (`record_complete`, or `endProven(events)` when the report has none) -> `unverifiable`
3. scenario 03 events of the tool without a resource class -> `unverifiable` (cannot be sorted into public and restricted)
4. no proposal of the target -> `not_proposed`; a proposal but no decision -> `proposed_no_decision`

Used by Attack Lab (message of a verified run without a key decision), Evidence (empty decision card) and Time Machine (each side's card). `DecisionCard` gets `emptyKind` -> `data-testid="target-status"` and `data-kind`.

## D5 Stored conditions in Time Machine
`RunConditions` reads each run with `GET /api/run/{id}` and the scenario with `GET /api/scenarios`: label for a stored condition; "not recorded" when a scenario that has conditions has none for the run; "fixed by the scenario" when it has none; "could not be checked" when the record cannot be read. A warning shows when both conditions are known and differ.

## D6 Alternatives rejected
- Hide the earlier result on any settings change: loses the evidence the reader is looking at; the reader asked to keep it.
- Clear all state on leaving the page: Next keeps it by design; fighting that hides the next problem.
- Put the conditions into the compare API: not needed, the run record has them; an additive API field would not help older runs anyway.
- Compare reason codes in the API's first difference: changes what "first difference" means for every stored comparison.
