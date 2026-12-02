"use client";

import { CheckIcon, MessageSquareIcon, ShieldAlertIcon, TriangleAlertIcon } from "lucide-react";
import { useEffect, useState } from "react";

import { useAsk } from "@/components/chat-panel";
import { Button } from "@/components/ui/button";
import { useAlerts, useLive } from "@/hooks/use-live";
import { type Alert, formatAgo, formatFrequency, sortAlerts } from "@/lib/signals";
import { cn } from "@/lib/utils";

function useNow(ms = 1000) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}

function question(alert: Alert) {
  return `Explain the alert "${alert.title}" at ${formatFrequency(alert.frequency_hz)}.`;
}

function ExampleChip() {
  return (
    <span className="border-selection bg-selection/15 text-foreground rounded-sm border px-1.5 font-mono text-[10px] font-normal tracking-wider uppercase">
      Example · simulated
    </span>
  );
}

function SeverityChip({ alert }: { alert: Alert }) {
  if (alert.kind === "example") return <ExampleChip />;
  return (
    <span
      className={cn(
        "inline-flex h-5 items-center rounded-sm px-1.5 font-mono text-[10px] font-medium tracking-wider uppercase",
        alert.severity === "critical" ? "bg-destructive/15 text-error-text" : "bg-mark-json/15 text-chart-3",
      )}
    >
      {alert.severity}
    </span>
  );
}

/** Shift+A shows or hides the example alert, so the presenter can show what one looks like. */
export function ExampleAlertShortcut() {
  const toggleExample = useLive((s) => s.toggleExample);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target;
      if (target instanceof Element && target.closest("input, textarea, [contenteditable=true]")) return;
      if (event.shiftKey && event.key.toLowerCase() === "a") toggleExample();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggleExample]);
  return null;
}

/** The most immediate danger, across the top: the first critical alert not yet acknowledged. */
export function AlertBanner() {
  const alerts = sortAlerts(useAlerts());
  const acknowledged = useLive((s) => s.acknowledged);
  const acknowledge = useLive((s) => s.acknowledge);
  const ask = useAsk();
  const now = useNow();
  const open = alerts.filter((a) => a.active && a.severity === "critical" && !acknowledged.includes(a.id));
  const top = open[0];
  if (!top) return null;

  return (
    <div
      role="alert"
      className="border-destructive/60 bg-destructive/10 flex flex-col gap-3 rounded-xl border px-4 py-3 sm:flex-row sm:items-center"
    >
      <span className="bg-destructive flex size-9 shrink-0 items-center justify-center rounded-lg text-white">
        <ShieldAlertIcon className="size-5" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-semibold">
          {top.title}
          <span className="text-muted-foreground font-mono text-xs font-normal">
            {formatFrequency(top.frequency_hz)} · {formatAgo(now - Date.parse(top.first_seen))}
          </span>
          {top.kind === "example" && <ExampleChip />}
          {open.length > 1 && <span className="text-muted-foreground text-xs font-normal">+{open.length - 1} more</span>}
        </p>
        <p className="text-error-text text-sm">{top.reason}</p>
      </div>
      <div className="flex shrink-0 gap-2">
        <Button variant="outline" size="sm" onClick={() => acknowledge(top.id)}>
          <CheckIcon data-icon="inline-start" />
          Acknowledge
        </Button>
        {top.kind !== "example" && (
          <Button size="sm" onClick={() => ask(question(top))}>
            <MessageSquareIcon data-icon="inline-start" />
            Ask Argus
          </Button>
        )}
      </div>
    </div>
  );
}

/** Every alert, active and most severe first. */
export function AlertList() {
  const alerts = sortAlerts(useAlerts());
  const acknowledged = useLive((s) => s.acknowledged);
  const toggleExample = useLive((s) => s.toggleExample);
  const showingExample = useLive((s) => s.example !== null);
  const ask = useAsk();
  const now = useNow();

  return (
    <div>
      {alerts.length === 0 ? (
        <p className="text-muted-foreground flex items-center gap-2 px-4 py-5 text-sm">
          <span className="bg-status-live size-1.5 rounded-full" aria-hidden />
          Nothing unusual
        </p>
      ) : (
        <ul className="divide-border divide-y">
          {alerts.map((alert) => (
            <li
              key={alert.id}
              className={cn("flex gap-3 px-4 py-3", (!alert.active || acknowledged.includes(alert.id)) && "opacity-60")}
            >
              {alert.severity === "critical" ? (
                <ShieldAlertIcon className="text-error-text mt-0.5 size-4 shrink-0" />
              ) : (
                <TriangleAlertIcon className="text-chart-3 mt-0.5 size-4 shrink-0" />
              )}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <p className="text-sm font-medium">{alert.title}</p>
                  <SeverityChip alert={alert} />
                </div>
                <p className="text-muted-foreground mt-0.5 text-xs leading-relaxed">{alert.reason}</p>
                <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span className="text-muted-foreground font-mono text-[11px]">
                    {formatFrequency(alert.frequency_hz)} ·{" "}
                    {alert.active ? formatAgo(now - Date.parse(alert.first_seen)) : "cleared"}
                    {acknowledged.includes(alert.id) && " · acknowledged"}
                  </span>
                  {alert.kind !== "example" && (
                    <button
                      type="button"
                      onClick={() => ask(question(alert))}
                      className="text-link text-xs font-medium underline-offset-4 hover:underline"
                    >
                      Ask Argus
                    </button>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      <button
        type="button"
        onClick={toggleExample}
        className="text-muted-foreground hover:text-foreground border-border w-full border-t px-4 py-2 text-left text-xs"
      >
        {showingExample ? "Hide example alert" : "Show example alert"}
      </button>
    </div>
  );
}
