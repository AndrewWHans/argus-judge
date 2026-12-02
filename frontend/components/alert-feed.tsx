"use client";

import { useAui } from "@assistant-ui/react";
import { ShieldAlertIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { useAlerts, useLive } from "@/hooks/use-live";
import { type Alert, formatFrequency, formatTime, sortAlerts } from "@/lib/signals";
import { cn } from "@/lib/utils";

/** How long a newly raised alert keeps its highlighted border. */
const FRESH_MS = 4000;

function useFresh(alerts: Alert[]): Set<string> {
  const known = useRef<Set<string> | null>(null);
  const [fresh, setFresh] = useState<Set<string>>(new Set());

  useEffect(() => {
    const ids = alerts.filter((alert) => alert.active).map((alert) => alert.id);
    if (known.current === null) {
      known.current = new Set(ids); // alerts already there on load are not "new"
      return;
    }
    const added = ids.filter((id) => !known.current!.has(id));
    for (const id of ids) known.current.add(id);
    if (!added.length) return;
    setFresh((current) => new Set([...current, ...added]));
    const timer = setTimeout(
      () => setFresh((current) => new Set([...current].filter((id) => !added.includes(id)))),
      FRESH_MS,
    );
    return () => clearTimeout(timer);
  }, [alerts]);

  return fresh;
}

function AlertCard({ alert, fresh }: { alert: Alert; fresh: boolean }) {
  const aui = useAui();
  const example = alert.kind === "example";
  const where = formatFrequency(alert.frequency_hz);

  return (
    <li
      className={cn(
        "rounded-md border p-3 transition-[border-color,box-shadow] duration-500",
        alert.active ? "border-destructive bg-destructive/10" : "border-border bg-card/50",
        fresh && "ring-destructive/40 ring-3",
      )}
    >
      <div className="flex items-start gap-2.5">
        <ShieldAlertIcon
          aria-hidden
          className={cn("mt-0.5 size-4 shrink-0", alert.active ? "text-error-text" : "text-muted-foreground")}
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <p className={cn("text-sm font-semibold", !alert.active && "text-muted-foreground")}>{alert.title}</p>
            {example && (
              <span className="border-selection bg-selection/15 rounded-md border px-1.5 text-xs">
                Example · simulated, not from the radio
              </span>
            )}
          </div>
          <p className="text-muted-foreground mt-0.5 font-mono text-xs">
            {formatTime(alert.first_seen)} · {where}
            {alert.active ? ` · ${alert.stop}` : ` · cleared ${formatTime(alert.cleared)}`}
          </p>
          <p className={cn("mt-1.5 text-sm", alert.active ? "text-error-text" : "text-muted-foreground")}>{alert.reason}</p>
          <p className="text-muted-foreground mt-1 text-sm">Next: {alert.check_next}</p>
        </div>
        {!example && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => aui.thread().append(`Explain the alert "${alert.title}" at ${where}.`)}
          >
            Ask
          </Button>
        )}
      </div>
    </li>
  );
}

export function AlertFeed() {
  const alerts = sortAlerts(useAlerts());
  const fresh = useFresh(alerts);
  const toggleExample = useLive((s) => s.toggleExample);
  const showingExample = useLive((s) => s.example !== null);
  const active = alerts.filter((alert) => alert.active).length;

  // Shift+A shows or hides the example alert, so the presenter can show what one looks like.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target;
      if (target instanceof Element && target.closest("input, textarea, [contenteditable=true]")) return;
      if (event.shiftKey && event.key.toLowerCase() === "a") toggleExample();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggleExample]);

  return (
    <section aria-label="Alerts" aria-live="polite" className="mb-6">
      {active === 0 && (
        <p className="text-muted-foreground flex items-center gap-2 px-1 text-sm">
          <span aria-hidden className="bg-status-live size-1.5 rounded-full" />
          Nothing unusual so far
        </p>
      )}
      {alerts.length > 0 && (
        <ul className="mt-2 flex flex-col gap-2">
          {alerts.map((alert) => (
            <AlertCard key={alert.id} alert={alert} fresh={fresh.has(alert.id)} />
          ))}
        </ul>
      )}
      <button
        type="button"
        onClick={toggleExample}
        className="text-muted-foreground hover:text-foreground mt-2 px-1 text-xs underline-offset-2 hover:underline"
      >
        {showingExample ? "Hide example alert" : "Show example alert"}
      </button>
    </section>
  );
}
