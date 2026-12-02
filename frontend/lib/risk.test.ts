// Run with `npm test` (Node's test runner through tsx). No browser, network or Laya needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { headline, logText, shownLevels, type RiskSummary } from "./risk";

const risk = (urgent: number, soon: number, log: number, normal: number) =>
  ({
    levels: [
      { level: "urgent", count: urgent },
      { level: "soon", count: soon },
      { level: "log", count: log },
      { level: "normal", count: normal },
    ],
  }) as RiskSummary;

test("empty levels are hidden, except Normal here", () => {
  assert.deepEqual(
    shownLevels(risk(2, 0, 1, 0)).map((entry) => entry.level),
    ["urgent", "log", "normal"],
  );
  assert.deepEqual(shownLevels(risk(0, 0, 0, 0)).map((entry) => entry.level), ["normal"]);
});

test("the headline names what needs doing first", () => {
  assert.equal(headline(risk(3, 1, 0, 4), "en"), "3 signals need action now");
  assert.equal(headline(risk(0, 1, 2, 4), "en"), "Nothing urgent: 1 signal to check soon");
  assert.equal(headline(risk(0, 0, 0, 4), "en"), "Everything here looks normal");
  assert.equal(headline(risk(1, 0, 0, 0), "en", true), "Possible jamming");
});

test("log sentences translate their kinds and levels", () => {
  const most = { key: "log.most", vars: { kind: "Drones", k: 4, n: 17 }, signal: 8 };
  assert.equal(logText(most, "en"), "The largest group looks like Drones: 4 of 17 signals.");
  const cautious = { key: "log.cautious", vars: { freq: "3.1 GHz", level: "soon" }, signal: 14 };
  assert.equal(
    logText(cautious, "es"),
    "La revisión del sitio no pudo ubicar la señal en 3.1 GHz, así que Argus la marca como Revisa pronto por precaución.",
  );
  assert.ok(logText(most, "fr").includes("Drones"));
});
