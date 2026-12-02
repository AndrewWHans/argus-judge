/**
 * Plain helpers for the Data page's Air View (components/data-page.tsx). Everything here is
 * computed from what the Laya service returned; nothing is estimated or made up.
 */
import type { SiteGroup, SiteReport } from "../hooks/use-analysis";

export type Tone = "ok" | "warn" | "bad" | "idle";

export const GROUP_TONE: Record<SiteGroup, Tone> = { expected: "ok", unknown: "warn", needs_review: "bad" };
export const VERDICT_TONE: Record<SiteReport["verdict"], Tone> = { normal: "ok", unknown: "warn", review: "bad" };
/** The order the counts are shown in: normal first, as on a status board. */
export const COUNT_ORDER: SiteGroup[] = ["expected", "unknown", "needs_review"];

/** Why a band is worth watching (pipeline/lookup.py bands_to_watch). */
export type WatchPriority = "restricted" | "any_signal" | "drone" | "safety";
export type WatchBand = { id: string; name: string; low_hz: number; high_hz: number; priority: WatchPriority; why: string };
export const WATCH_TONE: Record<WatchPriority, Tone> = {
  restricted: "bad",
  any_signal: "bad",
  drone: "warn",
  safety: "idle",
};

function scaled(hz: number): [number, string] {
  if (hz >= 1e9) return [hz / 1e9, "GHz"];
  if (hz >= 1e6) return [hz / 1e6, "MHz"];
  if (hz >= 1e3) return [hz / 1e3, "kHz"];
  return [hz, "Hz"];
}

const trim = (value: number) => String(Number(value.toPrecision(5)));

/** "2.437 GHz", or null when the result has no frequency (older results, the jamming entry). */
export function formatFrequency(hz: number | null | undefined): string | null {
  if (typeof hz !== "number" || !Number.isFinite(hz) || hz <= 0) return null;
  const [value, unit] = scaled(hz);
  return `${trim(value)} ${unit}`;
}

/** "2400–2483.5 MHz": both ends in the unit of the upper one. */
export function formatRange(lowHz: number, highHz: number): string {
  const [, unit] = scaled(highHz);
  const size = unit === "GHz" ? 1e9 : unit === "MHz" ? 1e6 : unit === "kHz" ? 1e3 : 1;
  return `${trim(lowHz / size)}–${trim(highHz / size)} ${unit}`;
}

/** A count as a share of the total, 0 to 100, for a meter bar. */
export function share(count: number, total: number): number {
  if (!(total > 0) || !(count > 0)) return 0;
  return Math.min(100, (count / total) * 100);
}

/** How many normal ("expected here") signals there are of each kind, most first. */
export function normalByKind(signals: SiteReport["signals"]): { kind: string; count: number }[] {
  const counts = new Map<string, number>();
  for (const signal of signals) {
    if (signal.group === "expected") counts.set(signal.kind, (counts.get(signal.kind) ?? 0) + 1);
  }
  return [...counts]
    .map(([kind, count]) => ({ kind, count }))
    .sort((a, b) => b.count - a.count || a.kind.localeCompare(b.kind));
}
