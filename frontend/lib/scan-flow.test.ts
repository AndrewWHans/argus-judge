// Run with `npm test` (Node's test runner through tsx). No browser, network or Laya needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { STAGES } from "./pipeline-trace";
import {
  finishedAt,
  LOG_HOLD_MS,
  logTimes,
  logVisible,
  makeFlow,
  scanLength,
  signalsFinished,
  stageCounts,
} from "./scan-flow";

const flow = makeFlow(17, 18000);
// The campus scene's log: start, bursts, notes tied to signals, the summary at the end.
const events = [-1, 0, 3, 5, 5, 7, 8, 9, 9, 13, 14, 14, 17].map((signal) => ({ signal }));

test("every stage starts at zero and ends with every signal", () => {
  assert.deepEqual(stageCounts(flow, 0), STAGES.map(() => 0));
  assert.deepEqual(stageCounts(flow, 18000), STAGES.map(() => 17));
});

test("signals flow through the stages together, later stages a little behind", () => {
  for (let elapsed = 0; elapsed <= 18000; elapsed += 250) {
    const counts = stageCounts(flow, elapsed);
    for (let stage = 1; stage < counts.length; stage += 1) assert.ok(counts[stage] <= counts[stage - 1]);
  }
  const middle = stageCounts(flow, 9000);
  assert.ok(middle[0] > 0 && middle[0] < 17 && middle[6] > 0, `${middle}`);
});

test("counts never go down as time passes", () => {
  let previous = stageCounts(flow, 0);
  for (let elapsed = 100; elapsed <= 20000; elapsed += 100) {
    const now = stageCounts(flow, elapsed);
    now.forEach((count, stage) => assert.ok(count >= previous[stage]));
    previous = now;
  }
});

test("a signal is heard once it is through the whole pipeline", () => {
  assert.equal(signalsFinished(flow, finishedAt(flow, 4) - 1), 4);
  assert.equal(signalsFinished(flow, finishedAt(flow, 4)), 5);
});

test("each log sentence is held at least 1.5 s and waits for its signal", () => {
  const times = logTimes(flow, events);
  assert.equal(times[0], 0);
  for (let i = 1; i < times.length; i += 1) {
    assert.ok(times[i] - times[i - 1] >= LOG_HOLD_MS);
    const signal = events[i].signal;
    if (signal >= 0 && signal < 17) assert.ok(times[i] >= finishedAt(flow, signal));
  }
  assert.ok(times.at(-1)! >= 18000);
});

test("the log only ever grows during a scan", () => {
  const times = logTimes(flow, events);
  let shown = 0;
  for (let elapsed = 0; elapsed <= 30000; elapsed += 50) {
    const now = logVisible(times, elapsed);
    assert.ok(now >= shown);
    shown = now;
  }
  assert.equal(shown, events.length);
});

test("a demo scan of the campus scene lasts 15 to 25 seconds", () => {
  const length = scanLength(flow, logTimes(flow, events));
  assert.ok(length >= 15000 && length <= 25000, `${length}`);
});

test("one signal still goes through every stage in turn", () => {
  const one = makeFlow(1, 7000);
  assert.deepEqual(stageCounts(one, 2500), [1, 1, 0, 0, 0, 0, 0]);
  assert.equal(signalsFinished(one, 7000), 1);
});
