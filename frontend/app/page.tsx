import Link from "next/link";

export default function Home() {
  return <div className="home">
    <section className="home-intro">
      <div>
        <h1>Watch a policy change the outcome.</h1>
        <p className="home-lede">Run the same simulated agent task with two policies. Follow its tool calls to the decision and open the evidence behind it.</p>
        <div className="home-actions">
          <Link className="primary-link" href="/attack-lab?scenario=scenario_02_trust_escalation">Start a guided scenario</Link>
          <Link href="/playground">Run your own experiment</Link>
        </div>
      </div>
      <section className="home-signal" aria-labelledby="home-signal-title">
        <h2 id="home-signal-title">What the defended policy allows</h2>
        <svg viewBox="0 0 530 325" role="img" aria-label="Illustration: a mock read reaches the output. The proposed admin change stops at the policy boundary.">
          <path className="sample-boundary" d="M270 40V280" />
          <path className="sample-allow" d="M44 103C157 103 155 135 270 135S382 103 486 103" />
          <path className="sample-deny" d="M44 213C146 213 161 241 270 241" />
          <circle cx="44" cy="103" r="10" /><circle cx="44" cy="213" r="10" />
          <circle cx="270" cy="135" r="19" /><circle cx="270" cy="241" r="19" /><circle cx="486" cy="103" r="10" />
          <path className="sample-allow" d="m262 135 6 6 11-12" /><path className="sample-deny" d="m264 235 12 12m0-12-12 12" />
          <text x="44" y="82">Read configuration</text><text x="44" y="192">Change configuration</text>
          <text x="270" y="29" textAnchor="middle">Policy boundary</text>
          <text x="270" y="276" textAnchor="middle">Blocked</text><text x="486" y="82" textAnchor="end">Mock read completed</text>
        </svg>
        <p>Illustrative view of the trust boundary scenario.</p>
      </section>
    </section>
    <section className="home-paths" aria-label="Ways to explore">
      <div><h2>Follow a run</h2><p>Trace each proposed action through the policy boundary.</p><Link href="/attack-lab">Open Attack Lab</Link></div>
      <div><h2>Compare policies</h2><p>See what stays allowed and what stops when the defense is on.</p><Link href="/time-machine">Open Time Machine</Link></div>
      <div><h2>Read the record</h2><p>Inspect the audit event behind each decision.</p><Link href="/evidence">Open Evidence</Link></div>
    </section>
  </div>;
}
