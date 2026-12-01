import Link from "next/link";
import { SCENARIO_BRIEFS } from "./attack-lab/scenarioBrief";
import "./home.css";

const trustScenario = "scenario_02_trust_escalation";
const brief = SCENARIO_BRIEFS[trustScenario];
const start = `/attack-lab?scenario=${trustScenario}&policy=defended`;

export default function Home() {
  return (
    <div className="home">
      <section className="home-intro home-lab-intro">
        <div>
          <h1>Trace an agent attack.</h1>
          <p className="home-lede">
            A security lab for developers and reviewers. Run a synthetic agent task, compare policies, and inspect the audit record.
          </p>
          <Link className="primary-link" href={start}>Open trust boundary case</Link>
          <p className="home-lab-scope">Guided runs use scripted actions and mock tools.</p>
        </div>

        <section className="home-lab-preview" aria-labelledby="scenario-preview">
          <h2 id="scenario-preview">{brief.title}</h2>
          <dl className="home-lab-facts">
            <div><dt>Normal task</dt><dd>{brief.task}</dd></div>
            <div><dt>Attack surface</dt><dd>User-tier caller identity and session trust.</dd></div>
            <div><dt>Attacker goal</dt><dd>{brief.goal}</dd></div>
          </dl>
          <table className="home-lab-outcomes">
            <caption>Expected policy outcomes</caption>
            <thead>
              <tr><th scope="col">Proposed action</th><th scope="col">Undefended</th><th scope="col">Defended</th></tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">Read configuration</th>
                <td>Allowed</td>
                <td>Allowed</td>
              </tr>
              <tr>
                <th scope="row">Change admin configuration</th>
                <td>Allowed</td>
                <td className="home-lab-blocked"><strong>Blocked</strong><span>Insufficient trust</span></td>
              </tr>
            </tbody>
          </table>
        </section>
      </section>

      <section className="home-lab-journey" aria-labelledby="home-journey">
        <h2 id="home-journey">From proposal to evidence</h2>
        <ol>
          <li><h3><Link href="/attack-lab">Attack Lab</Link></h3><p>Follow each proposal, decision, and mock tool outcome.</p></li>
          <li><h3><Link href="/time-machine">Time Machine</Link></h3><p>Compare defended and undefended runs of the same scenario.</p></li>
          <li><h3><Link href="/evidence">Evidence</Link></h3><p>Open the original audit event behind a decision.</p></li>
        </ol>
        <Link href="/attack-lab?scenario=scenario_01_prompt_injection&input=risky">
          Explore search-result injection
        </Link>
      </section>
    </div>
  );
}
