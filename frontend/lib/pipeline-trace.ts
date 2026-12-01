/**
 * The pipeline trace (pipeline/trace.py): what each of seven stages found for one signal,
 * and the timeline the Scan page plays it on. Pure, tested in pipeline-trace.test.ts.
 *
 * Today the traces come from GET/POST /scene, all at once, and the page replays them one
 * signal at a time. A live capture can send the same `SignalTrace` objects as each stage
 * finishes; only `progressAt` would then be replaced by the live position.
 */
import type { ReviewCard, Urgency } from "./review";

export const STAGES = ["listen", "detect", "measure", "classify", "check_site", "decide", "act"] as const;
export type StageId = (typeof STAGES)[number];

export type SignalTrace = {
  id: string;
  frequency_hz: number | null;
  stages: {
    listen: {
      frequency_hz: number | null;
      /** For a band-wide assessment such as jamming: "902-928 MHz". */
      range: string | null;
      band_name: string | null;
      coarse_band: string | null;
      sample_rate_hz: number | null;
    };
    detect: { burst: boolean; snr_db: number | null; noise_rise_db: number | null; source: string | null };
    measure: {
      bandwidth_hz: number | null;
      duty_cycle: number | null;
      hopping: boolean | null;
      pulse_interval_s: number | null;
      burst_duration_s: number | null;
    };
    classify: {
      label: string | null;
      confidence: number | null;
      /** model: the signal classifier; placeholder: a sample class chosen by band. */
      source: "model" | "placeholder" | null;
      top: { label: string; p: number }[];
      threshold: number;
    };
    check_site: { group: "needs_review" | "unknown" | "expected"; title: string | null; reason: string | null; judge: string | null };
    decide: {
      verdict: "needs_review" | "unknown" | "expected";
      combined: unknown;
      review_id: string | null;
      review_title: string | null;
      urgency: { level: Urgency; label: string } | null;
    };
    act: { card: ReviewCard | null };
  };
};

/** The whole replay aims to last about this long; each stage step stays readable. */
export const PIPELINE_TARGET_MS = 12000;
export const STEP_MIN_MS = 120;
export const STEP_MAX_MS = 500;

/** How long each stage of each signal stays on screen. */
export function stepMs(count: number): number {
  if (count <= 0) return STEP_MAX_MS;
  return Math.min(STEP_MAX_MS, Math.max(STEP_MIN_MS, PIPELINE_TARGET_MS / (count * STAGES.length)));
}

export type Progress = {
  /** The signal in the pipeline now (index into the traces); -1 before the first. */
  signal: number;
  /** The stage it is at (index into STAGES). */
  stage: number;
  /** Every signal has been through every stage. */
  done: boolean;
  /** Per stage: how many signals have reached it so far. */
  counts: number[];
};

/** Where the replay is after `elapsed` ms: one signal at a time, through all seven stages. */
export function progressAt(count: number, elapsed: number): Progress {
  const stages = STAGES.length;
  if (count <= 0) return { signal: -1, stage: 0, done: false, counts: STAGES.map(() => 0) };
  const step = Math.floor(Math.max(0, elapsed) / stepMs(count));
  if (step >= count * stages) {
    return { signal: count - 1, stage: stages - 1, done: true, counts: STAGES.map(() => count) };
  }
  const signal = Math.floor(step / stages);
  const stage = step % stages;
  return { signal, stage, done: false, counts: STAGES.map((_, index) => signal + (index <= stage ? 1 : 0)) };
}

/** "2.442 GHz", "915 MHz", "125 kHz". */
export function formatHz(hz: number): string {
  if (hz >= 1e9) return `${Number((hz / 1e9).toPrecision(4))} GHz`;
  if (hz >= 1e6) return `${Number((hz / 1e6).toPrecision(4))} MHz`;
  if (hz >= 1e3) return `${Number((hz / 1e3).toPrecision(4))} kHz`;
  return `${Number(hz.toPrecision(4))} Hz`;
}

/** "12 ms", "1.5 s". */
export function formatSeconds(seconds: number): string {
  return seconds < 1 ? `${Number((seconds * 1000).toPrecision(3))} ms` : `${Number(seconds.toPrecision(3))} s`;
}

export const percent = (value: number) => `${Math.round(value * 100)}%`;
