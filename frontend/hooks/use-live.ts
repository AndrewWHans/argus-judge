"use client";

import { create } from "zustand";

import { EXAMPLE_ALERT_ID, exampleAlert } from "@/lib/example-alert";
import { type Alert, EMPTY_SNAPSHOT, type Snapshot } from "@/lib/signals";

export const LISTENING_POLL_MS = 750;
export const IDLE_POLL_MS = 3000;

type Source = "radio" | "replay";

type LiveState = {
  snapshot: Snapshot;
  source: Source;
  /** A request that failed (service down, radio refused to start). */
  requestError: string | null;
  starting: boolean;
  /** The made-up alert for the demo, shown only in this browser. */
  example: Alert | null;
  setSource: (source: Source) => void;
  refresh: () => Promise<void>;
  start: () => Promise<void>;
  stop: () => Promise<void>;
  toggleExample: () => void;
};

async function call(path: string, method = "GET", body?: unknown): Promise<Snapshot> {
  let res: Response;
  try {
    const init: RequestInit = { method, cache: "no-store" };
    if (body !== undefined) {
      init.headers = { "Content-Type": "application/json" };
      init.body = JSON.stringify(body);
    }
    res = await fetch(`/api/pipeline/${path}`, init);
  } catch {
    throw new Error("The Argus service is not running.");
  }
  const payload = await res.json().catch(() => null);
  if (!res.ok) throw new Error(payload?.error || `The Argus service answered ${res.status}.`);
  return payload as Snapshot;
}

export const useLive = create<LiveState>((set, get) => ({
  snapshot: EMPTY_SNAPSHOT,
  source: "radio",
  requestError: null,
  starting: false,
  example: null,
  setSource: (source) => set({ source }),
  refresh: async () => {
    try {
      const snapshot = await call("live");
      set({ snapshot, requestError: null, source: snapshot.source ?? get().source });
    } catch (error) {
      set({ requestError: (error as Error).message });
    }
  },
  start: async () => {
    set({ starting: true, requestError: null });
    try {
      set({ snapshot: await call("live/start", "POST", { source: get().source }) });
    } catch (error) {
      set({ requestError: (error as Error).message });
    } finally {
      set({ starting: false });
    }
  },
  stop: async () => {
    try {
      set({ snapshot: await call("live/stop", "POST") });
    } catch (error) {
      set({ requestError: (error as Error).message });
    }
  },
  toggleExample: () => set({ example: get().example ? null : exampleAlert() }),
}));

/** Server alerts plus the example one, if shown. The example never leaves the browser. */
export function useAlerts(): Alert[] {
  const alerts = useLive((s) => s.snapshot.alerts);
  const example = useLive((s) => s.example);
  return example ? [example, ...alerts.filter((alert) => alert.id !== EXAMPLE_ALERT_ID)] : alerts;
}
