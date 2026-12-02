/**
 * Types and plain helpers for the reliability assessment on the Reliability and data page
 * (components/backend-view.tsx). The data comes from GET /model-health:
 * data/context/model_reliability.json and radios.json (built by
 * scripts/build_classifier_reliability.py from Gabriel's classifier files) and
 * data/context/known_issues.json. Tested in backend-view.test.ts.
 */
import type { RadioStatus, ReliabilityTier } from "../hooks/use-analysis";
import type { Tone } from "./air-view";

export type LabScore = {
  clean_windows: number;
  clean_accuracy: number;
  stress_windows: number;
  stress_accuracy: number;
};

/** One class at one place the model never trained on. */
export type PlaceResult = {
  place: string;
  class: string;
  label: string;
  detections: number;
  lab_only: number;
  with_other_places: number;
};

export type ClassEntry = {
  name: string;
  tier: ReliabilityTier;
  note: string;
  lab: LabScore | null;
  most_confused_with: { label: string; count: number; of: number } | null;
  places: PlaceResult[];
  training_rate_hz: { min: number; max: number };
  datasets: string[];
};

export type Source = {
  id: string;
  name: string;
  what: string;
  real_or_simulated: "real" | "simulated" | "both";
  recorded_by: string;
  licence: string;
  open_licence: boolean;
  note?: string;
};

export type IssueStatus = "open" | "in_progress" | "fixed";
export type KnownIssue = { id: string; title: string; detail: string; fix: string; status: IssueStatus };
export type Radio = { id: string; name: string; sample_rate_hz: number };

export type ModelHealth = {
  reliability: {
    model: { name: string; path: string; trained_on: string; threshold: number; classes: string[]; radio: Radio };
    headline: {
      lab_clean_accuracy: number;
      lab_stress_accuracy: number;
      room_detections: number;
      places: string;
      date: string;
    };
    tier_rule: string;
    classes: Record<string, ClassEntry>;
    unknown: string;
    datasets: Source[];
    previous_model: {
      name: string;
      model: string | null;
      window_accuracy: number | null;
      test_windows: number | null;
      created: string | null;
      note: string;
    } | null;
  };
  radios: {
    radios: Radio[];
    rule: string;
    compatibility: Record<string, Record<string, { status: RadioStatus; reason: string }>>;
  };
  known_issues: { source: string; issues: KnownIssue[] } | null;
};

export const TIER_TONE: Record<ReliabilityTier, Tone> = { well_tested: "ok", limited: "warn", not_tested: "idle" };
export const RADIO_TONE: Record<RadioStatus, Tone> = { supported: "ok", partial: "warn", not_supported: "bad" };
export const ISSUE_TONE: Record<IssueStatus, Tone> = { open: "warn", in_progress: "idle", fixed: "ok" };

/** "98.4%", "100%"; a dash for a missing value. */
export function percent(value: number | null | undefined): string {
  if (typeof value !== "number") return "–";
  const text = (value * 100).toFixed(1);
  return `${text.endsWith(".0") ? text.slice(0, -2) : text}%`;
}

/** "20 MS/s". */
export const rate = (hz: number) => `${Number((hz / 1e6).toPrecision(4))} MS/s`;

/** Every place result, worst first: where the model is least to be trusted comes first. */
export function placeResults(classes: Record<string, ClassEntry>): PlaceResult[] {
  return Object.values(classes)
    .flatMap((entry) => entry.places)
    .sort((a, b) => a.with_other_places - b.with_other_places || a.place.localeCompare(b.place));
}

const csvCell = (value: string | number) => {
  const text = String(value);
  return /[",\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
};

/** The per-class table as CSV, one row per class, for the "Download table" button. */
export function reliabilityCsv(data: ModelHealth): string {
  const header = [
    "class",
    "name",
    "tier",
    "lab_clean_accuracy",
    "lab_clean_windows",
    "lab_stress_accuracy",
    "lab_stress_windows",
    "new_places",
    "most_confused_with",
  ];
  const rows = Object.entries(data.reliability.classes).map(([id, entry]) => [
    id,
    entry.name,
    entry.tier,
    entry.lab ? entry.lab.clean_accuracy : "",
    entry.lab ? entry.lab.clean_windows : "",
    entry.lab ? entry.lab.stress_accuracy : "",
    entry.lab ? entry.lab.stress_windows : "",
    entry.places.map((place) => `${place.place} ${percent(place.with_other_places)} (${place.detections})`).join("; "),
    entry.most_confused_with ? `${entry.most_confused_with.label} (${entry.most_confused_with.count} of ${entry.most_confused_with.of})` : "",
  ]);
  return [header, ...rows].map((row) => row.map(csvCell).join(",")).join("\n") + "\n";
}
