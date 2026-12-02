// Run with `npm test` (Node's test runner through tsx). No browser or network needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { inspectFile, knownEmitters } from "./added-files";

test("a list of known emitters, as JSON, an object or CSV", () => {
  const list = [{ name: "Gate radio", low_mhz: 462.5, high_mhz: 462.75 }, { name: "Beacon", frequency_mhz: 433.92 }];
  assert.deepEqual(inspectFile(JSON.stringify(list)), { ok: true, role: "emitters", count: 2 });
  assert.deepEqual(inspectFile(JSON.stringify({ emitters: list })), { ok: true, role: "emitters", count: 2 });
  assert.deepEqual(inspectFile("name,frequency_mhz\nGate radio,462.6\n"), { ok: true, role: "emitters", count: 1 });
});

test("recordings and questions files are not taken any more", () => {
  assert.deepEqual(inspectFile('[{"center_frequency_hz": 915e6}]'), { ok: false, reason: "unknown" });
  const line = "2026-11-11, 20:00:00, 88000000, 98000000, 100000.00, 10, -60.1, -59.8, -60.3";
  assert.deepEqual(inspectFile(`${line}\n${line}\n`), { ok: false, reason: "unknown" });
  const questions = { mode: { type: "choice", instructions: "Which?", criteria: { a: "A", b: "B" } } };
  assert.deepEqual(inspectFile(JSON.stringify(questions)), { ok: false, reason: "unknown" });
});

test("anything else says why it cannot be used", () => {
  assert.deepEqual(inspectFile("  "), { ok: false, reason: "empty" });
  assert.equal(inspectFile("{oops").ok, false);
  assert.deepEqual(inspectFile('{"hello": 1}'), { ok: false, reason: "unknown" });
  assert.deepEqual(inspectFile("just some text"), { ok: false, reason: "unknown" });
});

test("only usable, fully read lists are sent", () => {
  const file = (name: string, text: string) => ({ id: name, name, text, check: inspectFile(text) });
  const emitters = file("known.json", '[{"name": "Gate radio", "frequency_mhz": 462.6}]');
  const broken = file("broken.json", "{oops");
  const reading = { id: "r", name: "still-reading.json", text: null, check: null };
  assert.deepEqual(knownEmitters([emitters, broken, reading]), [
    { name: "known.json", text: '[{"name": "Gate radio", "frequency_mhz": 462.6}]' },
  ]);
});
