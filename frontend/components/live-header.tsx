"use client";

import { Loader2Icon, PlayIcon, SquareIcon } from "lucide-react";

import eagleIcon from "@/app/eagle_icon.png";
import { Button } from "@/components/ui/button";
import { useLive } from "@/hooks/use-live";
import { cn } from "@/lib/utils";

const SOURCES = [
  { id: "radio", label: "Radio" },
  { id: "replay", label: "Replay" },
] as const;

export function LiveHeader() {
  const snapshot = useLive((s) => s.snapshot);
  const source = useLive((s) => s.source);
  const setSource = useLive((s) => s.setSource);
  const starting = useLive((s) => s.starting);
  const start = useLive((s) => s.start);
  const stop = useLive((s) => s.stop);
  const listening = snapshot.listening;
  const replaying = (listening ? snapshot.source : source) === "replay";

  return (
    <header className="border-border flex h-12 shrink-0 items-center gap-3 border-b px-4">
      <img src={eagleIcon.src} alt="" width={20} height={20} className="h-5 w-auto select-none" draggable={false} />
      <span className="text-base font-semibold tracking-tight">Argus</span>

      <p className="text-muted-foreground flex min-w-0 items-center gap-2 text-sm" role="status">
        <span
          aria-hidden
          className={cn("size-1.5 shrink-0 rounded-full", listening ? "bg-status-live animate-pulse" : "bg-muted-foreground/50")}
        />
        <span className="truncate">
          {listening ? `Listening · pass ${snapshot.passes + 1}` : snapshot.passes ? "Stopped" : "Not listening"}
        </span>
      </p>

      {replaying && (
        <span className="border-selection bg-selection/15 text-foreground rounded-md border px-1.5 py-0.5 text-xs">
          Replay · saved recordings
        </span>
      )}

      <div className="ms-auto flex items-center gap-2">
        <div
          role="radiogroup"
          aria-label="What to listen with"
          className="border-input flex rounded-lg border p-0.5"
        >
          {SOURCES.map((option) => (
            <button
              key={option.id}
              type="button"
              role="radio"
              aria-checked={source === option.id}
              disabled={listening || starting}
              onClick={() => setSource(option.id)}
              className={cn(
                "rounded-md px-2 py-0.5 text-xs transition-colors disabled:opacity-50",
                source === option.id ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground",
              )}
            >
              {option.label}
            </button>
          ))}
        </div>
        {listening ? (
          <Button variant="outline" onClick={() => void stop()}>
            <SquareIcon className="fill-current" />
            Stop
          </Button>
        ) : (
          <Button onClick={() => void start()} disabled={starting}>
            {starting ? <Loader2Icon className="animate-spin" /> : <PlayIcon />}
            Listen
          </Button>
        )}
      </div>
    </header>
  );
}
