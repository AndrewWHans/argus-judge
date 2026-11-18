// Run with `npm test` (Node's test runner through tsx). No browser, network or Laya needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import type { SiteReport } from "../hooks/use-analysis";
import { formatFrequency, formatRange, normalByKind, share } from "./air-view";

const signal = (id: string, group: "needs_review" | "unknown" | "expected", kind: string): SiteReport["signals"][number] => ({
  id,
  group,
  title: "t",
  kind,
  reason: "r",
  check_next: "n",
  protected: false,
});

test("frequencies read in the right unit", () => {
  assert.equal(formatFrequency(2.437e9), "2.437 GHz");
  assert.equal(formatFrequency(98.7e6), "98.7 MHz");
  assert.equal(formatFrequency(1575.42e6), "1.5754 GHz");
  assert.equal(formatFrequency(null), null);
  assert.equal(formatFrequency(undefined), null);
  assert.equal(formatFrequency(0), null);
});

test("band ranges use the upper end's unit", () => {
  assert.equal(formatRange(2400e6, 2483.5e6), "2.4–2.4835 GHz");
  assert.equal(formatRange(902e6, 928e6), "902–928 MHz");
});

test("meter shares stay between 0 and 100", () => {
  assert.equal(share(1, 4), 25);
  assert.equal(share(0, 4), 0);
  assert.equal(share(3, 0), 0);
  assert.equal(share(5, 4), 100);
});

test("normal signals are counted by kind, and only normal ones", () => {
  const counts = normalByKind([
    signal("1", "expected", "Wi-Fi & Bluetooth"),
    signal("2", "expected", "Radio stations"),
    signal("3", "expected", "Wi-Fi & Bluetooth"),
    signal("4", "needs_review", "Drones"),
    signal("5", "unknown", "Wi-Fi & Bluetooth"),
  ]);
  assert.deepEqual(counts, [
    { kind: "Wi-Fi & Bluetooth", count: 2 },
    { kind: "Radio stations", count: 1 },
  ]);
  assert.deepEqual(normalByKind([]), []);
});
