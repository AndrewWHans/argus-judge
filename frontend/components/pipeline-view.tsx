"use client";

import type { FC, ReactNode } from "react";
import {
  ActivityIcon,
  CheckIcon,
  ClipboardCheckIcon,
  EarIcon,
  MapPinIcon,
  RulerIcon,
  ScaleIcon,
  TagsIcon,
  type LucideIcon,
} from "lucide-react";

import { ReviewCardView } from "@/components/review-card";
import { useT } from "@/lib/i18n";
import {
  formatHz,
  formatSeconds,
  percent,
  STAGES,
  type Progress,
  type SignalTrace,
  type StageId,
} from "@/lib/pipeline-trace";
import { cn } from "@/lib/utils";

const ICONS: Record<StageId, LucideIcon> = {
  listen: EarIcon,
  detect: ActivityIcon,
  measure: RulerIcon,
  classify: TagsIcon,
  check_site: MapPinIcon,
  decide: ScaleIcon,
  act: ClipboardCheckIcon,
};

const GROUP_TEXT = {
  needs_review: "text-rose-400",
  unknown: "text-amber-300",
  expected: "text-emerald-400",
} as const;

const URGENCY_TEXT = { urgent: "text-rose-300", soon: "text-amber-200", log: "text-sky-200" } as const;

/** Which signal and stage the panel shows. Null follows the live position. */
export type PipelineSelection = { signal: number | null; stage: number | null };

const Row: FC<{ label: string; children: ReactNode; english?: boolean }> = ({ label, children, english }) => (
  <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-1">
    <dt className="text-muted-foreground w-36 shrink-0 text-xs">{label}</dt>
    <dd className="min-w-0 flex-1 text-sm" lang={english ? "en" : undefined}>
      {children}
    </dd>
  </div>
);

/** The real intermediate result of one signal at one stage. */
const StageDetail: FC<{ trace: SignalTrace; stage: StageId }> = ({ trace, stage }) => {
  const { t } = useT();
  const missing = <span className="text-muted-foreground">{t("pipe.notMeasured")}</span>;
  const value = (present: boolean, text: () => ReactNode) => (present ? text() : missing);
  const s = trace.stages;

  switch (stage) {
    case "listen":
      return (
        <dl>
          <Row label={t("pipe.band")} english>
            {s.listen.band_name ?? s.listen.coarse_band ?? missing}
            {s.listen.band_name && s.listen.coarse_band && (
              <span className="text-muted-foreground"> · {s.listen.coarse_band}</span>
            )}
          </Row>
          <Row label={t("pipe.frequency")}>
            {s.listen.range ?? value(s.listen.frequency_hz != null, () => formatHz(s.listen.frequency_hz!))}
          </Row>
          <Row label={t("pipe.sampleRate")}>
            {s.listen.sample_rate_hz != null ? (
              `${Number((s.listen.sample_rate_hz / 1e6).toPrecision(4))} MS/s`
            ) : (
              <span className="text-muted-foreground">{t("pipe.notRecorded")}</span>
            )}
          </Row>
        </dl>
      );
    case "detect":
      return (
        <dl>
          <Row label={t("pipe.burst")}>{s.detect.burst ? t("pipe.yes") : t("pipe.no")}</Row>
          {s.detect.noise_rise_db != null ? (
            <Row label={t("pipe.noiseRise")}>{`${s.detect.noise_rise_db} dB`}</Row>
          ) : (
            <Row label={t("pipe.aboveNoise")}>
              {value(s.detect.snr_db != null, () => `${s.detect.snr_db!.toFixed(1)} dB`)}
            </Row>
          )}
        </dl>
      );
    case "measure": {
      const m = s.measure;
      return (
        <dl>
          <Row label={t("pipe.width")}>{value(m.bandwidth_hz != null, () => formatHz(m.bandwidth_hz!))}</Row>
          <Row label={t("pipe.duty")}>{value(m.duty_cycle != null, () => percent(m.duty_cycle!))}</Row>
          <Row label={t("pipe.hopping")}>{value(m.hopping != null, () => (m.hopping ? t("pipe.yes") : t("pipe.no")))}</Row>
          <Row label={t("pipe.pulse")}>{value(m.pulse_interval_s != null, () => formatSeconds(m.pulse_interval_s!))}</Row>
          {m.burst_duration_s != null && <Row label={t("pipe.burstLength")}>{formatSeconds(m.burst_duration_s)}</Row>}
        </dl>
      );
    }
    case "classify": {
      const c = s.classify;
      if (c.top.length === 0) {
        return (
          <p className="text-muted-foreground text-sm">
            {c.source === "placeholder" && c.label ? t("pipe.placeholder", { label: c.label }) : t("pipe.noClassifier")}
          </p>
        );
      }
      return (
        <div className="flex flex-col gap-2">
          <ul className="flex flex-col gap-1.5">
            {c.top.map((entry) => (
              <li key={entry.label} className="grid grid-cols-[7rem_1fr_3rem] items-center gap-2 text-sm">
                <span className="truncate" lang="en">
                  {entry.label}
                </span>
                <span className="bg-muted relative h-2.5 overflow-hidden rounded-full">
                  <span
                    className={cn("absolute inset-y-0 left-0 rounded-full", entry.p >= c.threshold ? "bg-emerald-500" : "bg-amber-400")}
                    style={{ width: percent(entry.p) }}
                  />
                  <span aria-hidden className="bg-foreground/70 absolute inset-y-0 w-px" style={{ left: percent(c.threshold) }} />
                </span>
                <span className="text-muted-foreground text-end tabular-nums">{percent(entry.p)}</span>
              </li>
            ))}
          </ul>
          <p className="text-muted-foreground text-xs">{t("pipe.threshold", { p: percent(c.threshold) })}</p>
        </div>
      );
    }
    case "check_site": {
      const c = s.check_site;
      return (
        <dl>
          <Row label={t("pipe.siteCheck")}>
            <span className={GROUP_TEXT[c.group]}>{t(`group.${c.group}`)}</span>
            {c.title && (
              <span lang="en" className="text-muted-foreground">
                {" "}
                · {c.title}
              </span>
            )}
            {c.reason && (
              <span lang="en" className="text-muted-foreground mt-1 block text-xs leading-relaxed">
                {c.reason}
              </span>
            )}
          </Row>
          <Row label={t("pipe.judge")} english={Boolean(c.judge)}>
            {c.judge ?? <span className="text-muted-foreground">{t("pipe.judgeMissing")}</span>}
          </Row>
        </dl>
      );
    }
    case "decide": {
      const d = s.decide;
      return (
        <dl>
          <Row label={t("pipe.verdict")}>
            <span className={GROUP_TEXT[d.verdict]}>{t(`group.${d.verdict}`)}</span>
          </Row>
          <Row label={t("pipe.combined")}>
            {d.combined != null ? (
              <span lang="en">{typeof d.combined === "string" ? d.combined : JSON.stringify(d.combined)}</span>
            ) : (
              <span className="text-muted-foreground">{t("pipe.combinedMissing")}</span>
            )}
          </Row>
          <Row label={t("pipe.playbook")}>
            {d.review_id ? (
              <>
                <span lang="en">{d.review_title ?? d.review_id}</span>
                {d.urgency && <span className={cn("ms-2 text-xs font-semibold uppercase", URGENCY_TEXT[d.urgency.level])}>{t(`review.${d.urgency.level}`)}</span>}
              </>
            ) : (
              <span className="text-muted-foreground">{t("pipe.noReview")}</span>
            )}
          </Row>
        </dl>
      );
    }
    case "act":
      return s.act.card ? (
        <ReviewCardView card={s.act.card} />
      ) : (
        <p className="text-muted-foreground text-sm">{t("pipe.noCard")}</p>
      );
  }
};

/**
 * The scan as a pipeline: seven stages with running counts, then the current signal's
 * real result at the current stage. Click a stage to look at that step.
 */
export const PipelineView: FC<{
  traces: SignalTrace[];
  progress: Progress;
  /** A scan is playing; otherwise the stages are shown at rest. */
  active: boolean;
  selection: PipelineSelection;
  onSelect: (selection: PipelineSelection) => void;
}> = ({ traces, progress, active, selection, onSelect }) => {
  const { t } = useT();
  const signalIndex = selection.signal ?? progress.signal;
  const stageIndex = selection.stage ?? progress.stage;
  const trace = signalIndex >= 0 ? traces[signalIndex] : undefined;
  const pinned = selection.signal !== null || selection.stage !== null;

  return (
    <div className="flex flex-col gap-3">
      <ol aria-label={t("pipe.label")} className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1">
        {STAGES.map((stage, index) => {
          const Icon = ICONS[stage];
          const live = active && !progress.done && index === progress.stage;
          const finished = active && (progress.done || index < progress.stage);
          const shown = active && index === stageIndex;
          return (
            <li key={stage} className="min-w-[5.25rem] flex-1">
              <button
                type="button"
                disabled={!active || traces.length === 0}
                aria-current={live ? "step" : undefined}
                aria-pressed={shown}
                aria-label={t("pipe.stageCount", { stage: t(`stage.${stage}`), n: progress.counts[index] ?? 0 })}
                onClick={() => onSelect({ signal: signalIndex >= 0 ? signalIndex : null, stage: index })}
                className={cn(
                  "relative flex h-full w-full flex-col items-center gap-1 rounded-xl border px-1.5 py-2.5 text-center transition-colors outline-none focus-visible:ring-2 focus-visible:ring-ring/50 disabled:cursor-default motion-reduce:transition-none",
                  live
                    ? "border-emerald-500/70 bg-emerald-500/10 text-emerald-300 shadow-[0_0_14px] shadow-emerald-500/20"
                    : finished
                      ? "bg-muted/50 text-foreground border-transparent"
                      : "bg-muted/30 text-muted-foreground border-transparent",
                  shown && !live && "border-foreground/40",
                )}
              >
                {finished && (
                  <CheckIcon aria-hidden className="absolute top-1 right-1 size-3.5 text-emerald-400" strokeWidth={3} />
                )}
                <Icon aria-hidden className={cn("size-5", live && "animate-pulse motion-reduce:animate-none")} />
                <span className="text-[11px] leading-tight font-medium">{t(`stage.${stage}`)}</span>
                <span aria-hidden className="text-muted-foreground text-[11px] tabular-nums">
                  {active ? progress.counts[index] : "–"}
                </span>
              </button>
            </li>
          );
        })}
      </ol>

      {active && (
        <section
          aria-live="polite"
          aria-label={t(`stage.${STAGES[stageIndex]}`)}
          className="bg-muted/30 min-h-36 rounded-xl border p-4"
        >
          {trace ? (
            <>
              <header className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1">
                <h3 className="text-sm font-medium">{t(`stage.${STAGES[stageIndex]}`)}</h3>
                <span className="text-muted-foreground text-xs">
                  {trace.id === "jamming"
                    ? t("pipe.wholeBand")
                    : t("pipe.signal", { id: trace.id, n: signalIndex + 1, total: traces.length })}
                </span>
                {pinned && (
                  <button
                    type="button"
                    onClick={() => onSelect({ signal: null, stage: null })}
                    className="text-foreground ms-auto text-xs underline-offset-2 hover:underline"
                  >
                    {t("pipe.follow")}
                  </button>
                )}
              </header>
              <StageDetail trace={trace} stage={STAGES[stageIndex]} />
            </>
          ) : (
            <p className="text-muted-foreground text-sm">{t("pipe.waiting")}</p>
          )}
        </section>
      )}
    </div>
  );
};
