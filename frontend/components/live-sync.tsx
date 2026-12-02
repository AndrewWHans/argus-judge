"use client";

import { useEffect } from "react";

import { useAddedFiles } from "@/hooks/use-added-files";
import { IDLE_POLL_MS, LISTENING_POLL_MS, liveRole, useLive } from "@/hooks/use-live";
import { useProfile } from "@/hooks/use-profile";
import { knownEmitters } from "@/lib/added-files";

/**
 * Keeps the live snapshot fresh on every page (fast while listening), the device card
 * current while idle, and the service told who is listening: the role, its site answers
 * and the authorised-devices list, whenever they change.
 */
export function LiveSync() {
  const listening = useLive((s) => s.snapshot.listening);
  const refresh = useLive((s) => s.refresh);
  const refreshDevice = useLive((s) => s.refreshDevice);
  const profile = useProfile((s) => s.active);
  const answers = useProfile((s) => (s.active ? s.fields[s.active] : undefined));
  const files = useAddedFiles((s) => s.files);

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

  // The emitter texts only change when a list is added or removed.
  const emitters = JSON.stringify(knownEmitters(files).map((file) => file.name));
  useEffect(() => {
    if (!listening) return; // POST /live/start sends the role itself
    void fetch("/api/pipeline/live/role", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(liveRole()),
    }).then(() => refresh(), () => undefined);
  }, [listening, profile, answers, emitters, refresh]);

  return null;
}
