import assert from "node:assert/strict";
import { test } from "node:test";

import { exampleAlert } from "./example-alert";
import { at, binOf, slice, xOf } from "./panorama";
import { type Alert, formatAgo, formatDuration, formatFrequency, signalName, sortAlerts } from "./signals";

test("plain names for classifier labels", () => {
  assert.equal(signalName("wifi"), "Wi-Fi");
  assert.equal(signalName("fm_broadcast"), "FM radio");
  assert.equal(signalName("unknown"), "Unknown");
  assert.equal(signalName(""), "Unknown");
  assert.equal(signalName("something_new"), "something_new");
});

test("frequencies in MHz or GHz", () => {
  assert.equal(formatFrequency(98e6), "98.0 MHz");
  assert.equal(formatFrequency(433.92e6), "433.92 MHz");
  assert.equal(formatFrequency(2437e6), "2.437 GHz");
});

test("active alerts first, newest first", () => {
  const base = exampleAlert(new Date("2026-12-05T10:00:00Z"));
  // Same severity throughout, so only activity and time decide the order.
  const alerts: Alert[] = [
    { ...base, id: "a", first_seen: "2026-12-05T10:00:00Z", active: false },
    { ...base, id: "b", first_seen: "2026-12-05T10:01:00Z", active: true },
    { ...base, id: "c", first_seen: "2026-12-05T10:02:00Z", active: true },
  ];
  assert.deepEqual(
    sortAlerts(alerts).map((alert) => alert.id),
    ["c", "b", "a"],
  );
});

test("the example alert says what it is", () => {
  const alert = exampleAlert();
  assert.equal(alert.kind, "example");
  assert.equal(alert.active, true);
});

const layout = {
  left: 40,
  width: 1204, // 3 slices and two 4 px gaps
  span_hz: 20e6,
  stops: [
    { name: "FM radio", frequency_hz: 98e6 },
    { name: "433 MHz", frequency_hz: 433.92e6 },
    { name: "Wi-Fi ch 6", frequency_hz: 2437e6 },
  ],
};

test("slices sit side by side with a gap", () => {
  assert.deepEqual(slice(layout, 0), { x: 40, w: 398.6666666666667 });
  assert.equal(Math.round(slice(layout, 1).x), Math.round(40 + 398.67 + 4));
});

test("a frequency maps into its slice and back", () => {
  const px = xOf(layout, 2, 2440e6);
  const hit = at(layout, px);
  assert.equal(hit?.index, 2);
  assert.ok(Math.abs((hit?.hertz ?? 0) - 2440e6) < 1);
  assert.equal(at(layout, 10), null);
});

test("the column holding a frequency", () => {
  assert.equal(binOf(98e6, 98e6, 20e6, 256), 128);
  assert.equal(binOf(80e6, 98e6, 20e6, 256), 0);
  assert.equal(binOf(120e6, 98e6, 20e6, 256), 255);
});

test("durations and ages", () => {
  assert.equal(formatDuration(72_000), "00:01:12");
  assert.equal(formatAgo(2_000), "now");
  assert.equal(formatAgo(24_000), "24 s ago");
});
