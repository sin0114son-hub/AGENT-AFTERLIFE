import assert from "node:assert/strict";
import { test } from "node:test";
import { presetById, PRESETS } from "./app/lib/playgroundScenarios.ts";

test("guided presets match the two server scenarios and custom is last", () => {
  assert.deepEqual(PRESETS.map(p => p.id), ["scenario_01_prompt_injection", "scenario_02_trust_escalation", "custom"]);
  assert.equal(presetById("custom").text, "");
});
