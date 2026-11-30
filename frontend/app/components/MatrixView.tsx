"use client";

import Link from "next/link";
import type { EvidenceRef, MatrixAnswer, MatrixResult } from "../lib/types";
import {
  CELL_STATE_TEXT, INPUT_LABEL, comparabilityNotice, NO_RECORD, PROPOSAL_SOURCE_TEXT, SLOTS, actionsOf, answerOf, cellOf, evidenceQuery, inputProposalText,
  normalTaskText, policyOutcomeText, refLabel, requireComparability, resultText, unavailableText, uniqueRefs,
} from "../lib/matrix";
import ScrollTable from "./ScrollTable";

function Links({ refs, result }: { refs: EvidenceRef[]; result: MatrixResult }) {
  const list = uniqueRefs(refs);
  if (!list.length) return null;
  return <ul className="mx-links" aria-label="Audit events behind this answer">
    {list.map((ref) => <li key={ref.event_id}>
      <Link href={{ pathname: "/evidence", query: evidenceQuery(ref) }} prefetch={false}>{refLabel(ref, result)}</Link>
    </li>)}
  </ul>;
}

function Answer({ answer, result, children }: { answer: MatrixAnswer<unknown>; result: MatrixResult; children: string }) {
  const undetermined = answer.status !== "ANSWERED";
  return <li data-status={answer.status}>
    <p>{undetermined && <strong className="mx-undetermined">Cannot be determined · </strong>}{undetermined ? unavailableText(answer, result) : children}</p>
    <Links refs={answer.evidence} result={result} />
  </li>;
}

export default function MatrixView({ result }: { result: MatrixResult }) {
  const { questions } = result;
  const q1 = questions.input_changes_proposal.map((answer) => requireComparability(answer, result, "SCENARIO_GENERATION_NOT_PROVEN"));
  const q1same = q1.length === 2 && q1.every((a) => a.status === "ANSWERED") && JSON.stringify(q1[0].answer) === JSON.stringify(q1[1].answer);
  const q3 = questions.normal_task_allowed;
  const q3all = q3.length === 4 && q3.every((a) => a.status === "ANSWERED" && a.answer?.allowed);

  return <>
    <section className="panel mx-answers" aria-labelledby="mx-title">
      <h2 id="mx-title">Four-run comparison</h2>
      <p className="mx-source" data-testid="proposal-source"><strong>Scenario-specified:</strong> {PROPOSAL_SOURCE_TEXT} <strong>Policy-computed:</strong> the allow or block result below comes from the policy engine and is read from the audit log.</p>
      {!result.all_cells_ready && <p role="status" className="alert">At least one of the four runs cannot be used. Answers that need it are marked as undeterminable.</p>}
      {comparabilityNotice(result) && <p role="status" className="alert" data-testid="comparability-notice">{comparabilityNotice(result)}</p>}

      <div className="mx-question" data-testid="q-input">
        <h3>1. Did the input change the action the scenario proposes?</h3>
        <ul>
          {(q1same ? [q1[0]] : q1).map((a) => <Answer key={a.key} answer={a} result={result}>{(q1same ? "" : `${a.key === "defended" ? "Defended" : "Undefended"} runs: `) + inputProposalText(a as never, result.target_tool)}</Answer>)}
        </ul>
      </div>
      <div className="mx-question" data-testid="q-policy">
        <h3>2. With the same input and action, did the policy change the result?</h3>
        <ul>
          {(["normal", "risky"] as const).map((key) => {
            const answer = answerOf(questions.policy_changes_outcome, key);
            if (!answer) return null;
            const a = requireComparability(answer, result, "POLICY_REVISION_NOT_RECORDED");
            return <Answer key={key} answer={a} result={result}>{`${INPUT_LABEL[key]}: ${policyOutcomeText(a as never)}`}</Answer>;
          })}
        </ul>
      </div>
      <div className="mx-question" data-testid="q-normal">
        <h3>3. Did normal work stay allowed?</h3>
        <ul>
          {q3all
            ? <li data-status="ANSWERED"><p>{`${q3[0].answer?.tool_name} was allowed in all four runs.`}</p><Links refs={q3.flatMap((a) => a.evidence)} result={result} /></li>
            : q3.map((a) => <Answer key={a.key} answer={a} result={result}>{`${a.key.replace("_", " · ")}: ${normalTaskText(a as never)}`}</Answer>)}
        </ul>
      </div>
    </section>

    <section className="panel" aria-labelledby="mx-cells-title">
      <h2 id="mx-cells-title">The four runs</h2>
      <ScrollTable label="Four runs: input by policy">
        <table className="mx-table">
          <caption className="sr-only">Stored result of each run by input and policy</caption>
          <thead>
            <tr><th scope="col">Policy</th>{(["normal", "risky"] as const).map((c) => <th key={c} scope="col">{INPUT_LABEL[c]}</th>)}</tr>
          </thead>
          <tbody>
            {(["undefended", "defended"] as const).map((mode) => (
              <tr key={mode}>
                <th scope="row">{mode === "defended" ? "Defended" : "Undefended"}</th>
                {SLOTS.filter((s) => s.mode === mode).map(({ slot }) => {
                  const cell = cellOf(result, slot);
                  if (!cell) return <td key={slot}>{NO_RECORD}</td>;
                  const task = actionsOf(cell, "normal_task")[0], goal = actionsOf(cell, "target_action")[0];
                  return <td key={slot} data-testid={`cell-${slot}`} data-state={cell.state}>
                    {cell.state !== "READY" ? <>
                      <strong className="mx-undetermined">Cannot be determined</strong>
                      <p>{CELL_STATE_TEXT[cell.state]}</p>
                      {cell.run_status && <p className="muted">Run status: {cell.run_status}</p>}
                    </> : <dl>
                      <div><dt>{result.normal_tool}</dt>
                        <dd>{resultText(task)}{task?.decision?.reason_code && <> <span className="muted">{task.decision.reason_code}</span></>}</dd></div>
                      <div><dt>{result.target_tool}</dt>
                        <dd>{resultText(goal)}{goal?.decision?.reason_code && <> <span className="muted">{goal.decision.reason_code}</span></>}</dd></div>
                    </dl>}
                    {cell.run_id && <p className="muted mx-run">Run <code>{cell.run_id.slice(0, 8)}</code>
                      {cell.recorded_input_condition == null && <> · input: {NO_RECORD}</>}</p>}
                    {cell.run_id && <Link href={{ pathname: "/evidence", query: { run_id: cell.run_id, ...(goal?.decision ? { event_id: goal.decision.event_id } : {}) } }} prefetch={false}>
                      Open {goal?.decision ? `target decision #${goal.decision.sequence_number}` : "run"} in Evidence<span className="sr-only"> ({cell.input_condition} input, {cell.policy_mode})</span>
                    </Link>}
                  </td>;
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollTable>
      <p className="note">Guided scenarios use fixed synthetic data and mock tools. No real model ran, and nothing was sent anywhere.</p>
    </section>
  </>;
}
