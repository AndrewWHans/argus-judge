"use client";

import type { FC } from "react";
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

import { useT } from "@/lib/i18n";
import { STAGES, type StageId } from "@/lib/pipeline-trace";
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

/**
 * The seven pipeline stages in a row, each with how many signals it has processed and a
 * thin progress bar. Signals flow through them together; a finished stage turns green.
 */
export const PipelineView: FC<{
  /** Per stage, signals processed so far (lib/scan-flow.ts stageCounts). */
  counts: readonly number[];
  total: number;
  /** A scan is playing; otherwise the stages are shown at rest. */
  active: boolean;
}> = ({ counts, total, active }) => {
  const { t } = useT();
  return (
    <ol aria-label={t("pipe.label")} className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1">
      {STAGES.map((stage, index) => {
        const Icon = ICONS[stage];
        const done = active ? (counts[index] ?? 0) : 0;
        const finished = active && total > 0 && done >= total;
        const working = active && !finished && (done > 0 || (index === 0 ? true : (counts[index - 1] ?? 0) > 0));
        const name = t(`stage.${stage}`);
        return (
          <li
            key={stage}
            aria-label={t("flow.stageSr", { stage: name, k: done, n: total })}
            className={cn(
              "relative flex min-w-[5.25rem] flex-1 flex-col items-center gap-1 rounded-xl border px-1.5 pt-2.5 pb-2 text-center transition-colors duration-500 motion-reduce:transition-none",
              finished
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                : working
                  ? "border-foreground/20 bg-muted/60 text-foreground"
                  : "bg-muted/30 text-muted-foreground border-transparent",
            )}
          >
            {finished && (
              <CheckIcon aria-hidden className="absolute top-1 right-1 size-3.5 text-emerald-400" strokeWidth={3} />
            )}
            <Icon aria-hidden className="size-5" />
            <span className="text-[11px] leading-tight font-medium">{name}</span>
            <span aria-hidden className="text-muted-foreground text-[11px] tabular-nums">
              {active ? t("flow.stage", { k: done, n: total }) : "–"}
            </span>
            <span aria-hidden className="bg-muted mt-0.5 h-1 w-full overflow-hidden rounded-full">
              <span
                className={cn(
                  "block h-full rounded-full transition-[width] duration-500 motion-reduce:transition-none",
                  finished ? "bg-emerald-400" : "bg-foreground/60",
                )}
                style={{ width: total > 0 ? `${(done / total) * 100}%` : "0%" }}
              />
            </span>
          </li>
        );
      })}
    </ol>
  );
};
