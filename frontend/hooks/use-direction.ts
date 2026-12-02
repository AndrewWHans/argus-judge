"use client";

import { useEffect, useState } from "react";

import type { DirectionSummary } from "@/lib/direction";

/** How often to read the simulation's picture: it steps once a second. */
export const DIRECTION_POLL_MS = 2000;

/**
 * GET /direction, polled while mounted: the simulated direction to each drone, or
 * {available: false} when the simulation is not running. Null until the first answer.
 */
export function useDirection(): DirectionSummary | null {
  const [summary, setSummary] = useState<DirectionSummary | null>(null);
  useEffect(() => {
    let alive = true;
    const read = () =>
      fetch("/api/pipeline/direction", { cache: "no-store" })
        .then((res) => (res.ok ? res.json() : { available: false }))
        .then((next: DirectionSummary) => {
          if (alive) setSummary(next);
        })
        .catch(() => {
          if (alive) setSummary({ available: false });
        });
    void read();
    const id = setInterval(() => void read(), DIRECTION_POLL_MS);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, []);
  return summary;
}
