"use client";

import { useEffect, useState } from "react";

import { useAlerts, useLive } from "@/hooks/use-live";
import { formatDuration } from "@/lib/signals";
import { cn } from "@/lib/utils";

function Stat({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div className="bg-card border-border flex min-w-0 flex-col gap-1 rounded-xl border px-4 py-3">
      <p className="text-muted-foreground font-mono text-[10px] font-medium tracking-wider uppercase">{label}</p>
      <p className="flex items-baseline gap-1.5 font-mono text-xl font-medium tabular-nums">
        {value}
        {unit && <span className="text-muted-foreground truncate text-xs font-normal">{unit}</span>}
      </p>
    </div>
  );
}

/** Four numbers: how long, how many rounds, what kinds were heard, how many alerts. */
export function CaptureStats({ className }: { className?: string }) {
  const snapshot = useLive((s) => s.snapshot);
  const alerts = useAlerts().filter((alert) => alert.active);
  const critical = alerts.filter((alert) => alert.severity === "critical").length;
  const kinds = new Set(snapshot.stops.flatMap((stop) => stop.seen.filter((row) => row.steady).map((row) => row.name)));
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  const started = snapshot.started_at ? Date.parse(snapshot.started_at) : null;

  return (
    <div className={cn("grid grid-cols-2 gap-3 lg:grid-cols-4", className)}>
      <Stat
        label="Listening"
        value={started && snapshot.listening ? formatDuration(now - started) : "—"}
        unit={snapshot.listening ? (snapshot.source === "replay" ? "replay" : "live") : "stopped"}
      />
      <Stat label="Rounds" value={String(snapshot.passes)} unit={`${snapshot.plan.length || 12} stops each`} />
      <Stat label="Heard" value={String(kinds.size)} unit={kinds.size === 1 ? "kind of signal" : "kinds of signal"} />
      <Stat label="Alerts" value={String(alerts.length)} unit={critical ? `${critical} critical` : "none critical"} />
    </div>
  );
}
