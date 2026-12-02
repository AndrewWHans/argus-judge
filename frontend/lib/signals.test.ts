import assert from "node:assert/strict";
import { test } from "node:test";

import { exampleAlert } from "./example-alert";
import { type Alert, formatFrequency, signalName, sortAlerts } from "./signals";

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
