// What the live radio reports (GET /api/pipeline/live), and plain words for it.

export type Signal = {
  frequency_hz: number;
  bandwidth_hz: number | null;
  snr_db: number;
  class: string;
  confidence: number;
  guess: string;
  rule_class: string;
  triage: string;
  site_title: string;
};

export type Seen = {
  name: string;
  passes: number;
  of: number;
  confidence: number;
  steady: boolean;
};

export type StopView = {
  name: string;
  frequency_hz: number;
  band: string;
  spectrum_db: number[];
  peak_db: number;
  hidden: number;
  updated_at: string;
  signals: Signal[];
  seen: Seen[];
};

export type Alert = {
  id: string;
  kind: "site" | "jamming" | "unknown" | "example";
  title: string;
  reason: string;
  check_next: string;
  stop: string;
  frequency_hz: number;
  first_seen: string;
  last_seen: string;
  active: boolean;
  cleared?: string;
};

export type Snapshot = {
  listening: boolean;
  source: "radio" | "replay" | null;
  describe: string;
  passes: number;
  started_at: string | null;
  error: string | null;
  stops: StopView[];
  pending: string[];
  alerts: Alert[];
};

export const EMPTY_SNAPSHOT: Snapshot = {
  listening: false,
  source: null,
  describe: "",
  passes: 0,
  started_at: null,
  error: null,
  stops: [],
  pending: [],
  alerts: [],
};

const NAMES: Record<string, string> = {
  fm_broadcast: "FM radio",
  wifi: "Wi-Fi",
  bluetooth: "Bluetooth",
  cellular: "Cellular",
  keyfob_ook: "Key fob or sensor",
  carrier: "Steady tone",
  psk: "Digital signal",
  qam: "Digital signal",
  unknown: "Unknown",
};

/** Plain name for a classifier label ("wifi" -> "Wi-Fi"). */
export function signalName(label: string): string {
  return NAMES[label] ?? (label ? label : "Unknown");
}

/** "98.0 MHz", "433.92 MHz", "2.437 GHz". */
export function formatFrequency(hertz: number): string {
  if (hertz >= 1e9) return `${(hertz / 1e9).toFixed(3)} GHz`;
  const mhz = hertz / 1e6;
  return `${Number.isInteger(Math.round(mhz * 100) / 100) ? mhz.toFixed(1) : mhz.toFixed(2)} MHz`;
}

/** Local clock time of an ISO timestamp, "14:02:31". */
export function formatTime(iso: string | undefined | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
}

/** The label to show for a stop: its most-heard class over recent passes, or null if nothing was named. */
export function headline(stop: StopView): Seen | null {
  return stop.seen[0] ?? null;
}

/** Active alerts first, newest first within each group. */
export function sortAlerts(alerts: Alert[]): Alert[] {
  return [...alerts].sort((a, b) => {
    if (a.active !== b.active) return a.active ? -1 : 1;
    return b.first_seen.localeCompare(a.first_seen);
  });
}
