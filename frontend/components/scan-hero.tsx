"use client";

import { useEffect, useRef, useState, type FC } from "react";
import { RadarIcon } from "lucide-react";

import { LocationLine } from "@/components/location-line";
import { OpenPacketLink } from "@/components/packet";
import { PipelineView, type PipelineSelection } from "@/components/pipeline-view";
import { hasGpsInterference, type SensorLocation } from "@/lib/packet";
import { useAnalysis, type SiteGroup } from "@/hooks/use-analysis";
import { useProfile } from "@/hooks/use-profile";
import { useT, type MessageKey } from "@/lib/i18n";
import { formatHz, progressAt, STAGES, type SignalTrace } from "@/lib/pipeline-trace";
import { filledFields } from "@/lib/review";
import { cn } from "@/lib/utils";

type SceneSignal = {
  id: string;
  frequency_hz: number;
  /** The site check, from /scene. Missing if the band table could not be read. */
  kind?: string;
  title?: string;
  triage?: SiteGroup;
  /** What each pipeline stage found (pipeline/trace.py). */
  trace?: SignalTrace;
};

type Scene = {
  title: string;
  badge: string;
  signals: SceneSignal[];
  /** A band-wide jamming assessment, played after the signals. */
  jamming?: { trace: SignalTrace };
  /** From the site profile (/scene); null if it could not be read. */
  location?: SensorLocation | null;
};

const HEARD_SHOWN = 6;
const LAST_STAGE = STAGES.length - 1;
const FOLLOW: PipelineSelection = { signal: null, stage: null };

/** Dot color per site-check group: red needs a closer look, amber unknown, green normal. */
const DOT: Record<SiteGroup | "none", string> = {
  needs_review: "bg-rose-500",
  unknown: "bg-amber-400",
  expected: "bg-emerald-500",
  none: "bg-sky-400",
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
};

function likelyKey(signal: SceneSignal): MessageKey {
  if (signal.title === "Something on GPS") return "likely.gps";
  if (signal.title === "On the restricted list") return "likely.restricted";
  if (!signal.kind) return "likely.signal";
  return LIKELY_BY_KIND[signal.kind] ?? "likely.mystery";
}

function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(query.matches);
    const update = () => setReduced(query.matches);
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);
  return reduced;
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

/** The scene the Scan button will play, with each signal's pipeline trace. */
function useScene(): Scene | null {
  const sceneName = useAnalysis((s) => s.scene);
  const profile = useProfile((s) => s.active);
  const answers = useProfile((s) => (s.active ? s.fields[s.active] : undefined));
  const [scene, setScene] = useState<Scene | null>(null);
  const body = JSON.stringify({ name: sceneName, profile, fields: filledFields(answers) });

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

/**
 * The front page: one Scan button, then the scan as a pipeline (listen, detect, measure,
 * classify, check site, decide, act) for each signal of the scene, with what it found so far.
 * It plays a built-in scene and says so in a badge; it is not a live radio.
 */
export const ScanHero: FC<{
  scanning: boolean;
  onScan: () => void;
  /** Set when an earlier result exists; shows a "See last result" link instead of jumping to it. */
  onShowLast?: () => void;
  error?: string | null;
}> = ({ scanning, onScan, onShowLast, error }) => {
  const { t } = useT();
  const scene = useScene();
  const reduced = useReducedMotion();
  const elapsed = useElapsed(scanning && !reduced);
  const [selection, setSelection] = useState<PipelineSelection>(FOLLOW);

  useEffect(() => {
    if (scanning) setSelection(FOLLOW);
  }, [scanning]);

  const signals = scene?.signals ?? [];
  const traces = [
    ...signals.flatMap((signal) => (signal.trace ? [signal.trace] : [])),
    ...(scene?.jamming ? [scene.jamming.trace] : []),
  ];
  // With reduced motion there is no replay: every stage is done at once.
  const progress = progressAt(traces.length, reduced ? Number.POSITIVE_INFINITY : elapsed);
  // Signals the pipeline has reached so far, newest first.
  const reached = scanning ? signals.slice(0, Math.min(signals.length, progress.signal + 1)) : [];
  const heard = [...reached].reverse();
  const heardHidden = Math.max(0, heard.length - HEARD_SHOWN);

  const open = (signalId: string) => {
    const index = traces.findIndex((trace) => trace.id === signalId);
    if (index < 0) return;
    // A signal already through the pipeline opens on its review card.
    const stage = index < progress.signal || progress.done ? LAST_STAGE : progress.stage;
    setSelection({ signal: index, stage });
  };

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
          {scanning && !reduced && (
            <span aria-hidden className="absolute inset-0 animate-ping rounded-full border-2 border-emerald-500/40" />
          )}
          <RadarIcon aria-hidden className={cn("size-9", scanning && !reduced && "animate-spin [animation-duration:3s]")} />
        </button>
        <div className="min-w-0">
          <p className="text-2xl font-medium tracking-tight">
            {scanning ? (progress.done ? t("scan.thinking") : t("scan.listening")) : t("scan.title")}
          </p>
          <p role="status" className="text-muted-foreground mt-1 text-sm">
            {scanning
              ? progress.done
                ? t("scan.found", { n: signals.length })
                : t("scan.listeningAt", { site: scene?.title ?? t("scan.thisSite") })
              : t("scan.intro")}
          </p>
          {scene?.location && (
            <div className="mt-2">
              {/* The warning appears once the pipeline has reached a signal on GPS. */}
              <LocationLine location={scene.location} gpsInterference={hasGpsInterference(reached)} />
            </div>
          )}
        </div>
      </div>

      <div>
        <PipelineView
          traces={traces}
          progress={progress}
          active={scanning}
          selection={selection}
          onSelect={setSelection}
        />

        {/* Always mounted, so screen readers hear each signal as it is added. */}
        <div aria-live="polite" className="mt-4">
          {heard.length > 0 && (
            <>
              <h3 className="text-muted-foreground mb-1.5 text-xs font-medium tracking-wide uppercase">
                {t("scan.heard")}
              </h3>
              <ul className="flex flex-col gap-0.5">
                {heard.slice(0, HEARD_SHOWN).map((signal) => (
                  <li key={signal.id} className="fade-in slide-in-from-top-1 animate-in duration-200 motion-reduce:animate-none">
                    <button
                      type="button"
                      onClick={() => open(signal.id)}
                      className="hover:bg-muted/50 focus-visible:ring-ring/50 -mx-1.5 flex w-[calc(100%+0.75rem)] items-center gap-2 rounded-md px-1.5 py-0.5 text-start text-sm outline-none focus-visible:ring-2"
                    >
                      <span aria-hidden className={cn("size-2 shrink-0 rounded-full", DOT[signal.triage ?? "none"])} />
                      <span className="min-w-0 truncate">{t(likelyKey(signal))}</span>
                      {signal.triage && <span className="sr-only">, {t(`group.${signal.triage}`)}</span>}
                      <span className="text-muted-foreground ms-auto shrink-0 text-xs tabular-nums">
                        {formatHz(signal.frequency_hz)}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {heardHidden > 0 && (
                <p className="text-muted-foreground mt-1 text-xs">{t("scan.more", { n: heardHidden })}</p>
              )}
            </>
          )}
        </div>
      </div>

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
        {!scanning && <OpenPacketLink />}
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

      {error && !scanning && (
        <p role="alert" className="text-sm text-rose-400">
          {error}
        </p>
      )}
    </section>
  );
};
