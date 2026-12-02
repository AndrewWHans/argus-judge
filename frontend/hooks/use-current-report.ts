"use client";

import { useLive } from "@/hooks/use-live";
import type { SiteReport } from "@/lib/report-types";

export type CurrentReport = { report: SiteReport; source: "live" } | null;

/** The report the pages show: the live radio's, once it has heard something. */
export function useCurrentReport(): CurrentReport {
  const live = useLive((s) => s.snapshot.report ?? null);
  return live ? { report: live, source: "live" } : null;
}
