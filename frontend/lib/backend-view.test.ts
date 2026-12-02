// Run with `npm test` (Node's test runner through tsx). No browser, network or Laya needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { percent, placeResults, rate, reliabilityCsv, type ClassEntry, type ModelHealth } from "./backend-view";

const entry = (name: string, places: ClassEntry["places"], lab: ClassEntry["lab"] = null): ClassEntry => ({
  name,
  tier: "limited",
  note: "",
  lab,
  most_confused_with: null,
  places,
  training_rate_hz: { min: 20e6, max: 20e6 },
  datasets: ["lab"],
});

const place = (where: string, cls: string, score: number, n: number) => ({
  place: where,
  class: cls,
  label: cls,
  detections: n,
  lab_only: 0.1,
  with_other_places: score,
});

const classes = {
  bluetooth: entry("Bluetooth", [place("bedroom", "bluetooth", 0.98, 539)], {
    clean_windows: 80,
    clean_accuracy: 1,
    stress_windows: 61,
    stress_accuracy: 0.984,
  }),
  cellular: entry("Cellular, LTE", [place("library", "cellular", 0.5, 20), place("bedroom", "cellular", 0.372, 43)]),
};

test("percent drops a trailing .0 and marks a missing value", () => {
  assert.equal(percent(0.984), "98.4%");
  assert.equal(percent(1), "100%");
  assert.equal(percent(null), "–");
  assert.equal(rate(20e6), "20 MS/s");
});

test("place results come worst first", () => {
  assert.deepEqual(
    placeResults(classes).map((item) => `${item.place} ${item.class}`),
    ["bedroom cellular", "library cellular", "bedroom bluetooth"],
  );
});

test("the CSV has one row per class, quoting commas", () => {
  const csv = reliabilityCsv({ reliability: { classes } } as unknown as ModelHealth).trim().split("\n");
  assert.equal(csv.length, 3);
  assert.ok(csv[0].startsWith("class,name,tier,lab_clean_accuracy"));
  assert.equal(csv[1], "bluetooth,Bluetooth,limited,1,80,0.984,61,bedroom 98% (539),");
  assert.ok(csv[2].startsWith('cellular,"Cellular, LTE",limited,,,,,library 50% (20); bedroom 37.2% (43)'));
});
