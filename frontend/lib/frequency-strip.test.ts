// Run with `npm test` (Node's test runner through tsx). No browser, network or Laya needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { labelAnchor, STRIP_TICKS, stripPosition } from "./frequency-strip";

test("the strip runs from 100 MHz to 6 GHz", () => {
  assert.equal(stripPosition(100e6), 0);
  assert.equal(stripPosition(6e9), 1);
  assert.equal(stripPosition(50e6), 0);
  assert.equal(stripPosition(9e9), 1);
  assert.equal(stripPosition(0), 0);
});

test("ticks are in order left to right", () => {
  const positions = STRIP_TICKS.map((tick) => stripPosition(tick.hz));
  assert.deepEqual([...positions].sort((a, b) => a - b), positions);
  assert.deepEqual(
    STRIP_TICKS.map((tick) => tick.label),
    ["100 MHz", "433", "1 GHz", "GPS", "2.4 GHz", "5.8 GHz"],
  );
});

test("a label near an edge is anchored inside the strip", () => {
  assert.equal(labelAnchor(0.05), "start");
  assert.equal(labelAnchor(0.5), "center");
  assert.equal(labelAnchor(0.95), "end");
});
