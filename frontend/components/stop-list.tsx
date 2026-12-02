"use client";

import { useLive } from "@/hooks/use-live";
import { formatFrequency, headline, signalName, type StopView } from "@/lib/signals";
import { cn } from "@/lib/utils";

/** dB above the noise floor that fills a spectrum column. */
const FULL_SCALE_DB = 40;

function Spectrum({ levels }: { levels: number[] }) {
  if (!levels.length) return <div className="bg-muted/40 h-6 w-full rounded-sm" />;
  const width = levels.length;
  return (
    <svg
      viewBox={`0 0 ${width} 24`}
      preserveAspectRatio="none"
      className="text-foreground/60 h-6 w-full"
      aria-hidden
    >
      {levels.map((level, i) => {
        const h = Math.max(0.5, Math.min(1, level / FULL_SCALE_DB) * 24);
        return <rect key={i} x={i + 0.1} y={24 - h} width={0.8} height={h} fill="currentColor" />;
      })}
    </svg>
  );
}

function StopRow({ stop }: { stop: StopView }) {
  const top = headline(stop);
  const strongest = stop.signals[0];
  return (
    <li className="border-border grid grid-cols-[minmax(7rem,9rem)_1fr_minmax(8rem,11rem)] items-center gap-4 border-b px-1 py-2.5 last:border-b-0">
      <div className="min-w-0">
        <p className="truncate text-sm font-medium">{stop.name}</p>
        <p className="text-muted-foreground font-mono text-xs">{formatFrequency(stop.frequency_hz)}</p>
      </div>
      <Spectrum levels={stop.spectrum_db} />
      <div className="min-w-0 text-right">
        {top ? (
          <p className={cn("truncate text-sm", top.steady ? "text-foreground" : "text-muted-foreground")}>
            {top.steady && <span aria-hidden className="bg-status-live me-1.5 inline-block size-1.5 rounded-full align-middle" />}
            {signalName(top.name)}{" "}
            <span className="text-muted-foreground font-mono text-xs">
              {top.passes}/{top.of}
            </span>
          </p>
        ) : (
          <p className="text-muted-foreground text-sm">
            {strongest ? "Unknown" : "Nothing heard"}
          </p>
        )}
        {strongest ? (
          <p className="text-muted-foreground truncate font-mono text-xs">
            {strongest.class === "unknown" ? "unsure" : `${Math.round(strongest.confidence * 100)}%`}
            {strongest.rule_class && ` · rule: ${signalName(strongest.rule_class)}`}
          </p>
        ) : null}
      </div>
    </li>
  );
}

export function StopList() {
  const stops = useLive((s) => s.snapshot.stops);
  const pending = useLive((s) => s.snapshot.pending);
  const listening = useLive((s) => s.snapshot.listening);

  if (!stops.length) {
    return (
      <p className="text-muted-foreground px-1 py-6 text-sm">
        {listening ? "Listening to the first frequency..." : "Press Listen to start the radio."}
      </p>
    );
  }

  return (
    <section aria-label="What each frequency hears">
      <h2 className="text-muted-foreground mb-1 px-1 text-xs">What each frequency hears</h2>
      <ul>
        {stops.map((stop) => (
          <StopRow key={stop.name} stop={stop} />
        ))}
        {pending.map((name) => (
          <li key={name} className="text-muted-foreground border-border border-b px-1 py-2.5 text-sm last:border-b-0">
            {name} <span className="text-xs">· waiting</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
