/**
 * How a signal looks everywhere: its risk level's colour, a plain likely name, and its
 * frequency. Shared by the Scan page, the frequency strip and the report.
 */
import type { MessageKey } from "@/lib/i18n";
import { formatHz } from "@/lib/pipeline-trace";
import type { Level } from "@/lib/risk";

/** Dot colour per risk level, the same as the report's colour bar. */
export const LEVEL_DOT: Record<Level | "none", string> = {
  urgent: "bg-rose-500",
  soon: "bg-amber-400",
  log: "bg-sky-400",
  normal: "bg-emerald-500",
  none: "bg-muted-foreground",
};

/** A likely match, worded as a guess: the site check reads frequency and width, not content. */
const LIKELY_BY_KIND: Record<string, MessageKey> = {
  "Wi-Fi & Bluetooth": "likely.wifi",
  Drones: "likely.drone",
  GPS: "likely.gps",
  Aircraft: "likely.aircraft",
  Radar: "likely.radar",
  "Phone networks": "likely.phone",
  "Sensors & gadgets": "likely.sensor",
  "Radio stations": "likely.station",
  "Ham radio": "likely.ham",
  "Mystery signals": "likely.mystery",
  "Ships & boats": "likely.ship",
  "Satellite links": "likely.satellite",
  "Distress beacons": "likely.beacon",
  Jamming: "likely.jamming",
};

export function likelyKey(signal: { kind?: string; title?: string }): MessageKey {
  if (signal.title === "Something on GPS") return "likely.gps";
  if (signal.title === "On the restricted list") return "likely.restricted";
  if (signal.title === "Known at this site") return "likely.known";
  if (!signal.kind) return "likely.signal";
  return LIKELY_BY_KIND[signal.kind] ?? "likely.mystery";
}

export const frequencyText = (item: { frequency_hz: number | null; range?: string | null }) =>
  item.range ?? (item.frequency_hz ? formatHz(item.frequency_hz) : "");

