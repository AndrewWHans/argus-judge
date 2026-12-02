/**
 * The slim frequency strip: 100 MHz to 6 GHz on a log scale, so FM and 5.8 GHz both fit.
 * Pure, tested in frequency-strip.test.ts.
 */

export const STRIP_LOW_HZ = 100e6;
export const STRIP_HIGH_HZ = 6e9;

export const STRIP_TICKS = [
  { hz: 100e6, label: "100 MHz" },
  { hz: 433e6, label: "433" },
  { hz: 1e9, label: "1 GHz" },
  { hz: 1.575e9, label: "GPS" },
  { hz: 2.44e9, label: "2.4 GHz" },
  { hz: 5.8e9, label: "5.8 GHz" },
] as const;

/** Where a frequency sits on the strip, 0 (left) to 1 (right); off-scale values are pinned to the ends. */
export function stripPosition(hz: number): number {
  if (!(hz > 0)) return 0;
  const x = (Math.log(hz) - Math.log(STRIP_LOW_HZ)) / (Math.log(STRIP_HIGH_HZ) - Math.log(STRIP_LOW_HZ));
  return Math.min(1, Math.max(0, x));
}

/** How the live label is anchored so it never runs off the strip: left edge, centre or right edge. */
export function labelAnchor(position: number): "start" | "center" | "end" {
  if (position < 0.15) return "start";
  if (position > 0.85) return "end";
  return "center";
}
