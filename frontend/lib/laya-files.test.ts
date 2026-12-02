// Run with `npm test` (Node's test runner through tsx). No browser, network or Laya needed.
import assert from "node:assert/strict";
import { test } from "node:test";

import { filesForScan, inspectFile, scanInputs } from "./laya-files";

test("signal rows, as JSON or one object per line, are a recording", () => {
  assert.deepEqual(inspectFile('[{"center_frequency_hz": 915e6}, {"center_frequency_hz": 2.4e9}]'), {
    ok: true,
    role: "data",
    count: 2,
  });
  assert.deepEqual(inspectFile('{"center_frequency_hz": 1}\n{"center_frequency_hz": 2}\n'), { ok: true, role: "data", count: 2 });
});

test("an rtl_power or hackrf_sweep CSV is a recording", () => {
  const line = "2026-11-11, 20:00:00, 88000000, 98000000, 100000.00, 10, -60.1, -59.8, -60.3";
  assert.deepEqual(inspectFile(`${line}\n${line}\n`), { ok: true, role: "data", count: 2, sweep: true });
});

test("a Laya questions file is knowledge", () => {
  const questions = { mode: { type: "choice", instructions: "Which?", criteria: { a: "A", b: "B" } } };
  assert.deepEqual(inspectFile(JSON.stringify(questions)), { ok: true, role: "knowledge", count: 1 });
});

test("a list of known emitters, as JSON, an object or CSV", () => {
  const list = [{ name: "Gate radio", low_mhz: 462.5, high_mhz: 462.75 }, { name: "Beacon", frequency_mhz: 433.92 }];
  assert.deepEqual(inspectFile(JSON.stringify(list)), { ok: true, role: "emitters", count: 2 });
  assert.deepEqual(inspectFile(JSON.stringify({ emitters: list })), { ok: true, role: "emitters", count: 2 });
  assert.deepEqual(inspectFile("name,frequency_mhz\nGate radio,462.6\n"), { ok: true, role: "emitters", count: 1 });
});

test("anything else says why it cannot be used", () => {
  assert.deepEqual(inspectFile("  "), { ok: false, reason: "empty" });
  assert.equal(inspectFile("{oops").ok, false);
  assert.deepEqual(inspectFile('{"hello": 1}'), { ok: false, reason: "unknown" });
  assert.deepEqual(inspectFile("just some text"), { ok: false, reason: "unknown" });
});

const file = (name: string, text: string) => ({ id: name, name, text, check: inspectFile(text) });
const recording = file("capture.jsonl", '{"center_frequency_hz": 915e6}\n');
const emitters = file("known.json", '[{"name": "Gate radio", "frequency_mhz": 462.6}]');
const questions = file("questions.json", '{"mode": {"criteria": {"a": "A"}}}');
const broken = file("broken.json", "{oops");
const reading = { id: "r", name: "still-reading.json", text: null, check: null };

test("a scan sends each usable file under what it is", () => {
  assert.deepEqual(filesForScan([recording, emitters, questions, broken, reading]), {
    data: [{ name: "capture.jsonl", text: '{"center_frequency_hz": 915e6}\n' }],
    knowledge: [{ name: "questions.json", text: '{"mode": {"criteria": {"a": "A"}}}' }],
    emitters: [{ name: "known.json", text: '[{"name": "Gate radio", "frequency_mhz": 462.6}]' }],
  });
});

test("the demo scene keeps its name and adds the files; a recording scans alone", () => {
  assert.equal(scanInputs("scene", "drone", [recording]).scene, "drone");
  assert.deepEqual(scanInputs("scene", "drone", [recording]).data.map((item) => item.name), ["capture.jsonl"]);
  assert.equal(scanInputs("recording", "drone", [recording]).scene, null);
  assert.deepEqual(scanInputs("scene", "campus", []), { scene: "campus", data: [], knowledge: [], emitters: [] });
});
