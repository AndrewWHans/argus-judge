/**
 * The Scan page's pacing: signals flow through the seven stages together, later stages a
 * little behind, and the scan log adds one sentence at a time. Pure, tested in
 * scan-flow.test.ts.
 *
 * A demo scan is spread over the scene's pace (ARGUS_SCAN_PACE on the Laya service, 18 s by
 * default). A live trace would set the counts and the log from real progress instead.
 */
import { STAGES } from "./pipeline-trace";

/** Each log sentence stays the newest for at least this long. */
export const LOG_HOLD_MS = 1500;
/** Share of the pace one signal spends going through all seven stages. */
const PIPELINE_SHARE = 0.3;

export type Flow = { signals: number; stageMs: number; gapMs: number; paceMs: number };

export function makeFlow(signals: number, paceMs: number): Flow {
  const stages = STAGES.length;
  if (signals <= 1) return { signals: Math.max(0, signals), stageMs: paceMs / stages, gapMs: 0, paceMs };
  const stageMs = (paceMs * PIPELINE_SHARE) / stages;
  return { signals, stageMs, gapMs: (paceMs - stages * stageMs) / (signals - 1), paceMs };
}

/** When signal `index` has been through stage `stage` (0-based). */
export function stageDoneAt(flow: Flow, index: number, stage: number): number {
  return index * flow.gapMs + (stage + 1) * flow.stageMs;
}

/** When signal `index` is through the whole pipeline. */
export const finishedAt = (flow: Flow, index: number) => stageDoneAt(flow, index, STAGES.length - 1);

/** Per stage, how many signals it has processed after `elapsed` ms. Later stages lag. */
export function stageCounts(flow: Flow, elapsed: number): number[] {
  return STAGES.map((_, stage) => {
    let done = 0;
    while (done < flow.signals && stageDoneAt(flow, done, stage) <= elapsed) done += 1;
    return done;
  });
}

/** How many signals are through the whole pipeline (the Heard so far list). */
export const signalsFinished = (flow: Flow, elapsed: number) => stageCounts(flow, elapsed)[STAGES.length - 1];

/**
 * When each log sentence appears. A sentence about signal i waits until i is through the
 * pipeline; -1 is the start and `signals` or more the end. Each one also waits until the
 * one before has been on screen for LOG_HOLD_MS. The times never go down, so the visible
 * log only ever grows.
 */
export function logTimes(flow: Flow, events: readonly { signal: number }[]): number[] {
  const times: number[] = [];
  for (const event of events) {
    const anchor =
      event.signal < 0
        ? 0
        : event.signal >= flow.signals
          ? Math.max(flow.paceMs, flow.signals ? finishedAt(flow, flow.signals - 1) : 0)
          : finishedAt(flow, event.signal);
    const previous = times.at(-1);
    times.push(previous === undefined ? anchor : Math.max(anchor, previous + LOG_HOLD_MS));
  }
  return times;
}

/** How many log sentences are on screen after `elapsed` ms. */
export function logVisible(times: readonly number[], elapsed: number): number {
  let shown = 0;
  while (shown < times.length && times[shown] <= elapsed) shown += 1;
  return shown;
}

/** How long the scan view stays up: the pace, and the last sentence's full hold. */
export function scanLength(flow: Flow, times: readonly number[]): number {
  const last = times.at(-1);
  return Math.max(flow.paceMs, last === undefined ? 0 : last + LOG_HOLD_MS);
}
