/**
 * The scan as risk levels (pipeline/risk.py): what the report, the Scan page's log and
 * Package for HQ show. Types and pure helpers, tested in risk.test.ts.
 */
import { translate, translateKind, type Language, type MessageKey } from "./i18n";

export const LEVELS = ["urgent", "soon", "log", "normal"] as const;
export type Level = (typeof LEVELS)[number];

export type RiskItem = {
  id: string;
  title: string;
  kind: string;
  frequency_hz: number | null;
  range: string | null;
  /** A plain-English line: the playbook's "detected" sentence, or the site check's reason. */
  line: string;
  /** Rough distance from signal strength, "About 8 m" (live radio only; never a direction). */
  distance?: string | null;
};

export type RiskRow = {
  review_id: string;
  level: Level;
  title: string;
  line: string;
  first_step: string;
  /** The closest rough distance in the row, "About 3 m", when the radio measured one. */
  distance?: string | null;
  signals: string[];
  /** The signal whose full review card opens under "Next steps". */
  card_signal: string;
  priority: string;
};

export type LogEvent = { key: string; vars: Record<string, string | number>; signal: number };

export type RiskSummary = {
  levels: { level: Level; count: number }[];
  rows: { urgent: RiskRow[]; soon: RiskRow[] };
  log_group: { count: number; signals: RiskItem[] };
  normal: { count: number; kinds: { kind: string; count: number }[]; signals: RiskItem[] };
  signals: {
    id: string;
    kind: string;
    title: string;
    level: Level;
    frequency_hz: number | null;
    range: string | null;
    distance?: string | null;
  }[];
  tiles: { kind: string; count: number; level: Level; at_level: number }[];
  steps: { detected: number; named: number; cards: number };
  log: LogEvent[];
};

/** Labels for the levels, from the playbook's urgency labels plus "Normal here". */
export const LEVEL_LABEL: Record<Level, MessageKey> = {
  urgent: "review.urgent",
  soon: "review.soon",
  log: "review.log",
  normal: "group.expected",
};

export const countOf = (risk: RiskSummary, level: Level) =>
  risk.levels.find((entry) => entry.level === level)?.count ?? 0;

/** The levels shown at the top of the report: an empty one is hidden, except Normal here. */
export const shownLevels = (risk: RiskSummary) =>
  risk.levels.filter((entry) => entry.count > 0 || entry.level === "normal");

/** One scan log sentence in the chosen language. Kinds and levels are translated too. */
export function logText(event: LogEvent, language: Language): string {
  const vars: Record<string, string | number> = { ...event.vars };
  if (typeof vars.kind === "string") vars.kind = translateKind(vars.kind, language);
  if (typeof vars.level === "string" && vars.level in LEVEL_LABEL) {
    vars.level = translate(language, LEVEL_LABEL[vars.level as Level]);
  }
  return translate(language, event.key as MessageKey, vars);
}

/** The report's headline, from the levels: what needs doing first. */
export function headline(risk: RiskSummary, language: Language, jammed = false): string {
  const act = countOf(risk, "urgent");
  const soon = countOf(risk, "soon");
  const logged = countOf(risk, "log");
  const form = (n: number) => (n === 1 ? "one" : "other");
  if (jammed) return translate(language, "verdict.jamming");
  if (act) return translate(language, `risk.head.act.${form(act)}`, { n: act });
  if (soon) return translate(language, `risk.head.soon.${form(soon)}`, { n: soon });
  if (logged) return translate(language, `risk.head.log.${form(logged)}`, { n: logged });
  return translate(language, "risk.head.normal");
}
