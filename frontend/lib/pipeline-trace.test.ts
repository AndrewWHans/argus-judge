// Run with `npm test` (Node's test runner through tsx). No browser, network or Laya needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { formatHz, formatSeconds, progressAt, STAGES, stepMs, STEP_MAX_MS, STEP_MIN_MS } from "./pipeline-trace";

test("stepMs stays readable for few signals and short for many", () => {
  assert.equal(stepMs(1), STEP_MAX_MS);
  assert.equal(stepMs(4), 12000 / 28);
  assert.equal(stepMs(100), STEP_MIN_MS);
});

test("progressAt walks one signal through all seven stages, then the next", () => {
  const step = stepMs(2);
  assert.deepEqual(progressAt(2, 0), { signal: 0, stage: 0, done: false, counts: [1, 0, 0, 0, 0, 0, 0] });
  assert.deepEqual(progressAt(2, step * 3 + 1), { signal: 0, stage: 3, done: false, counts: [1, 1, 1, 1, 0, 0, 0] });
  assert.deepEqual(progressAt(2, step * 8), { signal: 1, stage: 1, done: false, counts: [2, 2, 1, 1, 1, 1, 1] });
});

test("progressAt ends with every stage counting every signal", () => {
  const end = progressAt(3, stepMs(3) * 3 * STAGES.length);
  assert.deepEqual(end, { signal: 2, stage: 6, done: true, counts: [3, 3, 3, 3, 3, 3, 3] });
});

test("progressAt with no signals is waiting at the first stage", () => {
  assert.deepEqual(progressAt(0, 5000), { signal: -1, stage: 0, done: false, counts: [0, 0, 0, 0, 0, 0, 0] });
});

test("formatHz and formatSeconds pick a readable unit", () => {
  assert.equal(formatHz(2.437e9), "2.437 GHz");
  assert.equal(formatHz(915e6), "915 MHz");
  assert.equal(formatHz(125e3), "125 kHz");
  assert.equal(formatSeconds(0.012), "12 ms");
  assert.equal(formatSeconds(1.5), "1.5 s");
});
