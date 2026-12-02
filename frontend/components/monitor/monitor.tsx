"use client";

import { ArrowLeftIcon, Loader2Icon, MessageSquareIcon, PlayIcon, RotateCcwIcon, SquareIcon } from "lucide-react";
import { useEffect, useState } from "react";

import eagleIcon from "@/app/eagle_icon.png";
import { ChatPanel, ChatProvider } from "@/components/chat-panel";
import { AlertBanner, AlertList, ExampleAlertShortcut } from "@/components/monitor/alerts";
import { CaptureStats } from "@/components/monitor/capture-stats";
import { DeviceCard } from "@/components/monitor/device-card";
import { PAD, SpectrumPanorama } from "@/components/monitor/spectrum-panorama";
import { Waterfall } from "@/components/monitor/waterfall";
import { StopList } from "@/components/stop-list";
import { Button } from "@/components/ui/button";
import { useChatPanel } from "@/hooks/use-chat-panel";
import { IDLE_POLL_MS, LISTENING_POLL_MS, useAlerts, useLive } from "@/hooks/use-live";
import { formatDuration, formatFrequency } from "@/lib/signals";
import { cn } from "@/lib/utils";

function Panel({
  title,
  aside,
  className,
  children,
}: {
  title: React.ReactNode;
  aside?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <section className={cn("bg-card border-border flex min-h-0 flex-col rounded-xl border", className)}>
      <header className="border-border flex h-10 shrink-0 items-center justify-between gap-3 border-b px-4">
        <h2 className="text-muted-foreground flex min-w-0 items-center gap-2 font-mono text-[11px] font-medium tracking-wider uppercase">
          {title}
        </h2>
        {aside}
      </header>
      {children}
    </section>
  );
}

/** Keep the snapshot fresh (fast while listening) and the device card current while idle. */
function Poll() {
  const listening = useLive((s) => s.snapshot.listening);
  const refresh = useLive((s) => s.refresh);
  const refreshDevice = useLive((s) => s.refreshDevice);

  useEffect(() => {
    void refresh();
    const id = setInterval(() => void refresh(), listening ? LISTENING_POLL_MS : IDLE_POLL_MS);
    return () => clearInterval(id);
  }, [listening, refresh]);

  useEffect(() => {
    if (listening) return;
    void refreshDevice();
    const id = setInterval(() => void refreshDevice(), 5000);
    return () => clearInterval(id);
  }, [listening, refreshDevice]);

  return null;
}

function Status() {
  const listening = useLive((s) => s.snapshot.listening);
  const source = useLive((s) => s.snapshot.source);
  const startedAt = useLive((s) => s.snapshot.started_at);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <span className="border-border hidden h-8 items-center gap-2 rounded-lg border px-3 font-mono text-xs sm:flex" role="status">
      <span aria-hidden className={cn("size-2 rounded-full", listening ? "bg-status-live animate-pulse" : "bg-muted-foreground")} />
      <span className="hidden tracking-wider uppercase sm:inline">
        {listening ? (source === "replay" ? "Replaying" : "Listening") : "Stopped"}
      </span>
      {listening && startedAt && <span className="text-muted-foreground tabular-nums">{formatDuration(now - Date.parse(startedAt))}</span>}
    </span>
  );
}

function SourceSwitch() {
  const source = useLive((s) => s.source);
  const setSource = useLive((s) => s.setSource);
  const listening = useLive((s) => s.snapshot.listening);
  const starting = useLive((s) => s.starting);
  return (
    <div role="radiogroup" aria-label="What to listen with" className="border-input flex h-8 items-center rounded-lg border p-0.5">
      {(["radio", "replay"] as const).map((id) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={source === id}
          disabled={listening || starting}
          onClick={() => setSource(id)}
          className={cn(
            "h-full rounded-md px-2 text-xs capitalize disabled:opacity-50",
            source === id ? "bg-secondary text-foreground" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {id}
        </button>
      ))}
    </div>
  );
}

function Header() {
  const listening = useLive((s) => s.snapshot.listening);
  const starting = useLive((s) => s.starting);
  const start = useLive((s) => s.start);
  const stop = useLive((s) => s.stop);
  const showChat = useChatPanel((s) => s.show);

  return (
    <header className="border-border bg-background/95 sticky top-0 z-20 border-b backdrop-blur">
      <div className="mx-auto flex h-14 max-w-[1600px] items-center gap-3 px-4 sm:px-6">
        <img src={eagleIcon.src} alt="" width={24} height={24} className="h-6 w-auto select-none" draggable={false} />
        <span className="text-base font-semibold tracking-tight">Argus</span>
        <span className="text-muted-foreground hidden font-mono text-[11px] tracking-wider uppercase md:inline">Signal monitor</span>
        <div className="ml-auto flex items-center gap-2">
          <Status />
          <SourceSwitch />
          {listening ? (
            <Button variant="outline" size="sm" onClick={() => void stop()}>
              <SquareIcon data-icon="inline-start" className="fill-current" />
              <span className="max-sm:sr-only">Stop</span>
            </Button>
          ) : (
            <Button variant="outline" size="sm" onClick={() => void start()} disabled={starting}>
              {starting ? <Loader2Icon data-icon="inline-start" className="animate-spin" /> : <PlayIcon data-icon="inline-start" />}
              <span className="max-sm:sr-only">Listen</span>
            </Button>
          )}
          <Button size="sm" onClick={showChat}>
            <MessageSquareIcon data-icon="inline-start" />
            <span className="max-sm:sr-only">Chat</span>
          </Button>
        </div>
      </div>
    </header>
  );
}

function Problems() {
  const requestError = useLive((s) => s.requestError);
  const radioError = useLive((s) => s.snapshot.error);
  const message = requestError ?? radioError;
  if (!message) return null;
  return <p role="alert" className="border-destructive bg-destructive/10 text-error-text rounded-xl border px-4 py-3 text-sm">{message}</p>;
}

function SpectrumPanel() {
  const zoom = useLive((s) => s.zoom);
  const setZoom = useLive((s) => s.setZoom);
  const resetHold = useLive((s) => s.resetHold);
  const plan = useLive((s) => s.snapshot.plan);
  const zoomed = plan.find((stop) => stop.name === zoom);

  return (
    <Panel
      title={
        zoomed ? (
          <>
            <button type="button" onClick={() => setZoom(null)} className="hover:text-foreground flex items-center gap-1 uppercase">
              <ArrowLeftIcon className="size-3" /> All stops
            </button>
            <span>· {zoomed.name} · {formatFrequency(zoomed.frequency_hz)}</span>
          </>
        ) : (
          `Spectrum · ${plan.length || 12} stops`
        )
      }
      aside={
        <div className="flex items-center gap-4">
          <span className="text-muted-foreground hidden items-center gap-3 font-mono text-[10px] md:flex">
            <span className="flex items-center gap-1.5">
              <span className="bg-foreground/85 h-px w-3" />
              latest
            </span>
            <span className="flex items-center gap-1.5">
              <span className="border-muted-foreground/60 w-3 border-t border-dashed" />
              max hold
            </span>
            <span className="flex items-center gap-1.5">
              <span className="border-status-live w-3 border-t border-dashed" />
              noise
            </span>
          </span>
          <Button variant="ghost" size="xs" onClick={resetHold}>
            <RotateCcwIcon data-icon="inline-start" />
            Reset hold
          </Button>
        </div>
      }
    >
      <div className="h-[260px] px-1 pt-1">
        <SpectrumPanorama />
      </div>
      <div className="border-border border-t pb-3">
        <div className="flex items-center justify-between px-4 py-2">
          <span className="text-muted-foreground font-mono text-[10px] tracking-wider uppercase">Waterfall</span>
          <span className="text-muted-foreground font-mono text-[10px]">newest on top · one row per round</span>
        </div>
        <div className="h-[200px]" style={{ marginLeft: PAD.left + 4, marginRight: PAD.right + 4 }}>
          <Waterfall className="rounded-sm" />
        </div>
      </div>
    </Panel>
  );
}

function AskCard() {
  const show = useChatPanel((s) => s.show);
  return (
    <section className="border-border flex flex-col gap-3 rounded-xl border border-dashed p-4">
      <p className="text-sm font-semibold tracking-tight">Ask about what Argus hears</p>
      <Button onClick={show}>
        <MessageSquareIcon data-icon="inline-start" />
        Open chat
      </Button>
    </section>
  );
}

function Body() {
  const chatOpen = useChatPanel((s) => s.open);
  const alerts = useAlerts().filter((alert) => alert.active).length;
  return (
    <main className={cn("mx-auto flex max-w-[1600px] flex-col gap-4 px-4 py-4 sm:px-6", chatOpen && "lg:pr-[436px]")}>
      <Problems />
      <AlertBanner />
      <CaptureStats />
      <div className={cn("grid gap-4", chatOpen ? "2xl:grid-cols-[minmax(0,1fr)_340px]" : "lg:grid-cols-[minmax(0,1fr)_360px]")}>
        <div className="flex min-w-0 flex-col gap-4">
          <SpectrumPanel />
          <Panel title="What each frequency hears">
            <StopList />
          </Panel>
        </div>
        <aside className="flex min-w-0 flex-col gap-4">
          <Panel title="Receiver">
            <DeviceCard />
          </Panel>
          <Panel title={`Alerts · ${alerts}`} className="max-h-[520px]">
            <div className="min-h-0 overflow-y-auto">
              <AlertList />
            </div>
          </Panel>
          <AskCard />
        </aside>
      </div>
    </main>
  );
}

/**
 * The main page: what the receiver hears as it happens, the most immediate danger first,
 * the device that is listening, and the way into the chat (a panel that opens on the right).
 */
export function Monitor() {
  return (
    <ChatProvider>
      <Poll />
      <ExampleAlertShortcut />
      <div className="bg-background text-foreground min-h-dvh">
        <Header />
        <Body />
      </div>
      <ChatPanel />
    </ChatProvider>
  );
}
