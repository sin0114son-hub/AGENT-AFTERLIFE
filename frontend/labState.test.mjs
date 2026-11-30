import assert from "node:assert/strict";
import { test } from "node:test";
import { isRunId, labSearch, resolveSettings, sameAsSettings, sanitizeCompleted, trialKey } from "./app/attack-lab/labState.ts";

const S1 = "scenario_01_prompt_injection", S2 = "scenario_02_trust_escalation", S3 = "scenario_03_resource_scope";
const scenarios = [
  { scenario_id: S2, name: "02", input_conditions: [], default_input_condition: null },
  { scenario_id: S1, name: "01", input_conditions: ["risky", "normal"], default_input_condition: "risky" },
  { scenario_id: S3, name: "03" }, // an older server sends no condition fields at all
];
const RUN = "0f7c2a56-8d0e-4b6f-9a55-3c1d2e4f5a6b";

test("a direct link restores scenario, input and policy", () => {
  const { settings, run } = resolveSettings(`?scenario=${S1}&input=normal&policy=undefended`, scenarios);
  assert.deepEqual(settings, { scenario: S1, mode: "undefended", input: "normal" });
  assert.equal(run, undefined);
});

test("values the page cannot honour fall back instead of being believed", () => {
  // the input of a scenario that offers none is dropped
  assert.deepEqual(resolveSettings(`?scenario=${S2}&input=normal&policy=defended`, scenarios).settings, { scenario: S2, mode: "defended", input: undefined });
  assert.equal(resolveSettings(`?scenario=${S3}&input=risky`, scenarios).settings.input, undefined);
  // unknown scenario, input and policy
  assert.deepEqual(resolveSettings("?scenario=nonsense&input=weird&policy=bogus", scenarios).settings, { scenario: S2, mode: "defended", input: undefined });
  assert.equal(resolveSettings(`?scenario=${S1}&input=weird`, scenarios).settings.input, "risky"); // the scenario's own default
  assert.equal(resolveSettings(`?scenario=${S1}`, scenarios).settings.input, "risky");
  assert.deepEqual(resolveSettings("", []).settings, { scenario: "", mode: "defended", input: undefined });
});

test("only a well-formed run id is carried over", () => {
  assert.equal(resolveSettings(`?scenario=${S1}&run=${RUN}`, scenarios).run, RUN);
  for (const bad of ["x", "../etc", `${RUN}&x=1`, "javascript:alert(1)", " "]) assert.equal(resolveSettings(`?run=${encodeURIComponent(bad)}`, scenarios).run, undefined, bad);
  assert.ok(isRunId(RUN) && !isRunId(undefined) && !isRunId(5));
});

test("settings and the shown run survive a round trip through the URL", () => {
  for (const settings of [{ scenario: S1, mode: "undefended", input: "normal" }, { scenario: S1, mode: "defended", input: "risky" }, { scenario: S2, mode: "defended", input: undefined }]) {
    const back = resolveSettings("?" + labSearch(settings, RUN), scenarios);
    assert.deepEqual(back.settings, settings);
    assert.equal(back.run, RUN);
  }
  assert.ok(!labSearch({ scenario: S2, mode: "defended" }).includes("input"));
  assert.ok(!labSearch({ scenario: S1, mode: "defended", input: "normal" }, "not-an-id").includes("run="));
});

test("a shown run is current only when scenario, policy and (where offered) input all match", () => {
  const run = { scenario: S1, mode: "defended", input: "risky", inputRecorded: true };
  const now = { scenario: S1, mode: "defended", input: "risky" };
  assert.equal(sameAsSettings(run, now, true), true);
  assert.equal(sameAsSettings(run, { ...now, input: "normal" }, true), false);   // Normal chosen after a Risky run
  assert.equal(sameAsSettings(run, { ...now, mode: "undefended" }, true), false); // policy is a different condition
  assert.equal(sameAsSettings(run, { ...now, scenario: S2, input: undefined }, false), false);
  assert.equal(sameAsSettings(undefined, now, true), true);
  // a scenario without input conditions ignores the input
  assert.equal(sameAsSettings({ scenario: S2, mode: "defended" }, { scenario: S2, mode: "defended" }, false), true);
  // a stored run whose input was not recorded cannot be said to match any chosen input
  assert.equal(sameAsSettings({ scenario: S1, mode: "defended", inputRecorded: false }, now, true), false);
});

test("the completed-run map read from storage keeps only well-formed entries", () => {
  const good = { [`${S1}:normal:defended`]: RUN, [`${S2}::undefended`]: RUN };
  assert.deepEqual(sanitizeCompleted({ ...good, "bad key": RUN, [`${S1}:odd:defended`]: RUN, [`${S1}:risky:defended`]: "not-an-id", [`${S1}:risky:undefended`]: 7 }), good);
  for (const junk of [null, undefined, "x", 5, [RUN], []]) assert.deepEqual(sanitizeCompleted(junk), {});
  assert.equal(trialKey({ scenario: S1, mode: "defended", input: "normal" }), `${S1}:normal:defended`);
  assert.equal(trialKey({ scenario: S2, mode: "undefended" }), `${S2}::undefended`);
  // the key never mixes conditions: a Normal and a Risky run of one policy are different trials
  assert.notEqual(trialKey({ scenario: S1, mode: "defended", input: "normal" }), trialKey({ scenario: S1, mode: "defended", input: "risky" }));
});
