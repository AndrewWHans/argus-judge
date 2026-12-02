"use client";

import type { FC } from "react";

import { useT } from "@/lib/i18n";
import { LEVEL_DOT } from "@/lib/level-style";
import { labelAnchor, STRIP_TICKS, stripPosition } from "@/lib/frequency-strip";
import type { Level } from "@/lib/risk";
import { cn } from "@/lib/utils";

export type StripSignal = {
  id: string;
  frequency_hz: number | null;
  level?: Level;
  /** Plain name and frequency, "Possible drone · 5.78 GHz". */
  label: string;
};

const ANCHOR = { start: "translate-x-0", center: "-translate-x-1/2", end: "-translate-x-full" } as const;

/**
 * A slim line from 100 MHz to 6 GHz with a dot per signal, coloured by its risk level. While
 * scanning, the newest dot carries the only label, which moves on as the next one arrives;
 * compact (on the report) shows dots only, with the label on hover. Clicking a dot selects it.
 */
export const FrequencyStrip: FC<{
  signals: readonly StripSignal[];
  newestId?: string | null;
  selectedId?: string | null;
  onSelect?: (id: string) => void;
  compact?: boolean;
}> = ({ signals, newestId, selectedId, onSelect, compact = false }) => {
  const { t } = useT();
  const placed = signals.filter((signal) => signal.frequency_hz);
  const newest = compact ? undefined : placed.find((signal) => signal.id === newestId);
  const newestX = newest ? stripPosition(newest.frequency_hz!) : 0;

  return (
    <div role="group" aria-label={t("strip.label")} className={cn("px-1", compact ? "pt-1" : "pt-6")}>
      <div className="relative h-5">
        <span aria-hidden className="bg-foreground/25 absolute inset-x-0 top-1/2 h-px" />
        {STRIP_TICKS.map((tick) => (
          <span
            key={tick.label}
            aria-hidden
            className="bg-foreground/25 absolute top-1/2 h-2 w-px -translate-y-1/2"
            style={{ left: `${stripPosition(tick.hz) * 100}%` }}
          />
        ))}
        {placed.map((signal) => {
          const x = stripPosition(signal.frequency_hz!);
          const selected = signal.id === selectedId;
          const dot = cn(
            "absolute top-1/2 block -translate-x-1/2 -translate-y-1/2 rounded-full",
            compact ? "size-2" : "size-2.5",
            LEVEL_DOT[signal.level ?? "none"],
            selected && "ring-foreground ring-2 ring-offset-1 ring-offset-background",
            signal.id === newestId && !compact && "fade-in zoom-in-50 animate-in duration-300 motion-reduce:animate-none",
          );
          return onSelect ? (
            <button
              key={signal.id}
              type="button"
              title={signal.label}
              aria-label={signal.label}
              aria-pressed={selected}
              onClick={() => onSelect(signal.id)}
              className={cn(dot, "focus-visible:ring-ring/50 outline-none focus-visible:ring-2")}
              style={{ left: `${x * 100}%` }}
            />
          ) : (
            <span key={signal.id} title={signal.label} className={dot} style={{ left: `${x * 100}%` }}>
              <span className="sr-only">{signal.label}</span>
            </span>
          );
        })}
        {newest && (
          // The one live label, on the newest dot; it moves as each new signal arrives.
          <span
            key={newest.id}
            aria-hidden
            className={cn(
              "bg-background/95 fade-in animate-in pointer-events-none absolute -top-6 max-w-[70%] truncate rounded-md border px-1.5 py-0.5 text-[11px] leading-tight whitespace-nowrap shadow-sm duration-200 motion-reduce:animate-none",
              ANCHOR[labelAnchor(newestX)],
            )}
            style={{ left: `${newestX * 100}%` }}
          >
            {newest.label}
          </span>
        )}
      </div>
      {!compact && (
        <div aria-hidden className="text-muted-foreground relative mt-1 h-4 text-[11px]">
          {STRIP_TICKS.map((tick) => {
            const x = stripPosition(tick.hz);
            return (
              <span
                key={tick.label}
                className={cn("absolute whitespace-nowrap", ANCHOR[labelAnchor(x)])}
                style={{ left: `${x * 100}%` }}
              >
                {tick.label}
              </span>
            );
          })}
        </div>
      )}
    </div>
  );
};
