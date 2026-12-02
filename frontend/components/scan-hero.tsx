"use client";

import { useEffect, useMemo, useRef, useState, type FC } from "react";
import { FileAudioIcon, RadarIcon } from "lucide-react";

import { LocationLine } from "@/components/location-line";
import { RecordingPanel } from "@/components/added-files";
import { PipelineView } from "@/components/pipeline-view";
import { hasGpsInterference, type SensorLocation } from "@/lib/packet";
import { useAnalysis } from "@/hooks/use-analysis";
import { useProfile } from "@/hooks/use-profile";
import { useT, type MessageKey } from "@/lib/i18n";
import { formatHz } from "@/lib/pipeline-trace";
import { scanInputs } from "@/lib/laya-files";
import { filledFields } from "@/lib/review";
import { LEVEL_LABEL, logText, type Level, type RiskSummary } from "@/lib/risk";
import { logTimes, logVisible, makeFlow, scanLength, signalsFinished, stageCounts } from "@/lib/scan-flow";
import { cn } from "@/lib/utils";

type Scene = {
  title: string;
  badge: string;
  signals: { id: string; frequency_hz: number; kind?: string; title?: string }[];
  /** The same risk summary the report will show (pipeline/risk.py): levels and the scan log. */
  risk?: RiskSummary | null;
  /** Seconds to spread the demo scan over (ARGUS_SCAN_PACE). */
  pace_s?: number;
  /** From the site profile (/scene); null if it could not be read. */
  location?: SensorLocation | null;
};

type Heard = { id: string; kind?: string; title?: string; level?: Level; frequency_hz: number | null; range?: string | null };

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

/** Elapsed milliseconds since scanning started, updated every frame while scanning. */
function useElapsed(active: boolean) {
  const [elapsed, setElapsed] = useState(0);
  const start = useRef<number | null>(null);
  useEffect(() => {
    if (!active) {
      start.current = null;
      setElapsed(0);
      return;
    }
    let frame = 0;
    const tick = (now: number) => {
      start.current ??= now;
      setElapsed(now - start.current);
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [active]);
  return elapsed;
}

/** What the next scan will play (the demo scene and/or added recordings), with its risk summary and log. */
function useScene(): Scene | null {
  const sceneName = useAnalysis((s) => s.scene);
  const source = useAnalysis((s) => s.source);
  const files = useAnalysis((s) => s.files);
  const profile = useProfile((s) => s.active);
  const answers = useProfile((s) => (s.active ? s.fields[s.active] : undefined));
  const [scene, setScene] = useState<Scene | null>(null);
  const body = useMemo(() => {
    const { scene: name, ...added } = scanInputs(source, sceneName, files);
    return JSON.stringify({ name, ...added, profile, fields: filledFields(answers) });
  }, [source, sceneName, files, profile, answers]);

  useEffect(() => {
    const controller = new AbortController();
    // POST, so the phone numbers on the review cards stay out of the URL.
    fetch("/api/pipeline/scene", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body,
      signal: controller.signal,
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (data?.signals) setScene(data);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [body]);
  return scene;
}

export const frequencyText = (item: { frequency_hz: number | null; range?: string | null }) =>
  item.range ?? (item.frequency_hz ? formatHz(item.frequency_hz) : "");

/**
 * The front page: one Scan button, then the scan as it happens: seven stages with how far
 * each has got, what Argus is thinking as a growing log, and the signals heard so far.
 * It plays a built-in scene and says so in a badge; it is not a live radio.
 */
export const ScanHero: FC<{
  scanning: boolean;
  onScan: () => void;
  /** Set when an earlier result exists; shows a "See last result" link instead of jumping to it. */
  onShowLast?: () => void;
  error?: { message: string; field: string | null } | null;
}> = ({ scanning, onScan, onShowLast, error }) => {
  const { t, language } = useT();
  const scene = useScene();
  const [recording, setRecording] = useState(false);
  const setScanMinMs = useAnalysis((s) => s.setScanMinMs);
  const elapsed = useElapsed(scanning);

  const risk = scene?.risk ?? null;
  const entries: Heard[] = risk?.signals ?? scene?.signals ?? [];
  const log = useMemo(() => risk?.log ?? [], [risk]);
  const flow = useMemo(() => makeFlow(entries.length, (scene?.pace_s ?? 18) * 1000), [entries.length, scene?.pace_s]);
  const times = useMemo(() => logTimes(flow, log), [flow, log]);

  // The scan view stays up until the log has had its say, even if Laya is quicker.
  useEffect(() => {
    if (scene) setScanMinMs(scanLength(flow, times));
  }, [scene, flow, times, setScanMinMs]);

  const counts = stageCounts(flow, elapsed);
  const finished = scanning ? signalsFinished(flow, elapsed) : 0;
  const heard = entries.slice(0, finished).reverse();
  const lines = scanning ? log.slice(0, logVisible(times, elapsed)) : [];
  const settled = scanning && finished === entries.length && lines.length === log.length;

  return (
    <section
      aria-label={t("scan.title")}
      className="fade-in slide-in-from-bottom-1 animate-in fill-mode-both flex flex-col gap-5 duration-200 motion-reduce:animate-none"
    >
      <div className="flex items-center gap-4">
        <button
          type="button"
          onClick={onScan}
          disabled={scanning}
          aria-label={scanning ? t("scan.scanning") : t("scan.title")}
          className={cn(
            "relative flex size-20 shrink-0 items-center justify-center rounded-full border-2 transition-colors outline-none focus-visible:ring-4 focus-visible:ring-ring/50 motion-reduce:transition-none",
            scanning
              ? "border-emerald-500/60 bg-emerald-500/10 text-emerald-400"
              : "border-foreground/20 bg-muted/60 hover:border-emerald-500/60 hover:bg-emerald-500/10 hover:text-emerald-400",
          )}
        >
          {scanning && (
            <span
              aria-hidden
              className="absolute inset-0 animate-ping rounded-full border-2 border-emerald-500/40 [animation-duration:2.5s] motion-reduce:hidden"
            />
          )}
          <RadarIcon aria-hidden className={cn("size-9", scanning && "animate-spin [animation-duration:4s] motion-reduce:animate-none")} />
        </button>
        <div className="min-w-0">
          <p className="text-2xl font-medium tracking-tight">
            {scanning ? (settled ? t("scan.thinking") : t("scan.listening")) : t("scan.title")}
          </p>
          <p role="status" className="text-muted-foreground mt-1 text-sm">
            {scanning
              ? settled
                ? t("scan.found", { n: entries.length })
                : t("scan.listeningAt", { site: scene?.title ?? t("scan.thisSite") })
              : t("scan.intro")}
          </p>
          {scene?.location && (
            <div className="mt-2">
              {/* The warning appears once a signal on GPS has been heard. */}
              <LocationLine location={scene.location} gpsInterference={hasGpsInterference(heard)} />
            </div>
          )}
        </div>
      </div>

      <PipelineView counts={counts} total={entries.length} active={scanning} />

      {scanning && (
        <div className="grid gap-3 md:grid-cols-2">
          <section aria-label={t("flow.thinking")} className="bg-muted/30 rounded-xl border p-4">
            <h3 className="text-muted-foreground mb-2 text-xs font-medium tracking-wide uppercase">{t("flow.thinking")}</h3>
            {/* Lines are only ever added during a scan, so a reader never loses their place. */}
            <ol aria-live="polite" className="flex flex-col gap-1.5 text-sm leading-relaxed">
              {lines.map((event, index) => (
                <li
                  key={`${event.key}-${index}`}
                  className={cn(
                    "fade-in animate-in duration-700 motion-reduce:animate-none",
                    index < lines.length - 1 && "text-muted-foreground",
                  )}
                >
                  {logText(event, language)}
                </li>
              ))}
            </ol>
          </section>

          <section aria-label={t("flow.heard", { k: heard.length, n: entries.length })} className="bg-muted/30 rounded-xl border p-4">
            <h3 className="text-muted-foreground mb-2 text-xs font-medium tracking-wide uppercase">
              {t("flow.heard", { k: heard.length, n: entries.length })}
            </h3>
            <ul aria-live="polite" className="flex flex-col gap-1">
              {heard.map((signal) => (
                <li
                  key={signal.id}
                  className="fade-in slide-in-from-top-1 animate-in flex items-center gap-2 text-sm duration-500 motion-reduce:animate-none"
                >
                  <span aria-hidden className={cn("size-2 shrink-0 rounded-full", LEVEL_DOT[signal.level ?? "none"])} />
                  <span className="min-w-0 truncate">{t(likelyKey(signal))}</span>
                  {signal.level && <span className="sr-only">, {t(LEVEL_LABEL[signal.level])}</span>}
                  <span className="text-muted-foreground ms-auto shrink-0 text-xs tabular-nums">{frequencyText(signal)}</span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        {!scanning && (
          <button
            type="button"
            onClick={onScan}
            className="bg-foreground text-background rounded-full px-5 py-2 text-sm font-medium transition-opacity hover:opacity-90 motion-reduce:transition-none"
          >
            {t("scan.start")}
          </button>
        )}
        {!scanning && (
          <button
            type="button"
            aria-expanded={recording}
            aria-controls="use-recording"
            onClick={() => setRecording((open) => !open)}
            className="hover:bg-muted/70 flex items-center gap-2 rounded-full border px-4 py-2 text-sm font-medium transition-colors motion-reduce:transition-none"
          >
            <FileAudioIcon aria-hidden className="size-4" />
            {t("rec.use")}
          </button>
        )}
        {!scanning && onShowLast && (
          <button
            type="button"
            onClick={onShowLast}
            className="text-foreground text-sm underline-offset-2 hover:underline"
          >
            {t("scan.seeLast")}
          </button>
        )}
      </div>

      {recording && !scanning && <RecordingPanel id="use-recording" onClose={() => setRecording(false)} />}

      {error && !scanning && !(recording && error.field) && (
        <p role="alert" className="text-sm text-rose-400">
          {error.message}
        </p>
      )}
    </section>
  );
};
