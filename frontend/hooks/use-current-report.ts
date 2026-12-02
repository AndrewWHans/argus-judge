"use client";

import { useAnalysis, type SiteReport } from "@/hooks/use-analysis";
import { useLive } from "@/hooks/use-live";

export type CurrentReport = { report: SiteReport; source: "live" | "scan" } | null;

/**
 * The report the pages show: the live radio's while it is listening (or once it has heard
 * something and no scan was asked for since), otherwise the last scan or recording.
 */
export function useCurrentReport(): CurrentReport {
  const live = useLive((s) => s.snapshot.report ?? null);
  const listening = useLive((s) => s.snapshot.listening);
  const scanned = useAnalysis((s) => (s.showResult ? (s.summary?.site_report ?? null) : null));
  if (live && (listening || !scanned)) return { report: live, source: "live" };
  return scanned ? { report: scanned, source: "scan" } : null;
}
