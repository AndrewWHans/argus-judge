"use client";

import type { FC } from "react";
import { CompassIcon, TriangleAlertIcon } from "lucide-react";

import { useDirection } from "@/hooks/use-direction";
import { compassPoint, RING, rowText, type DirectionThreat } from "@/lib/direction";
import { useT, type MessageKey } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** Dot colour by trend: getting closer is the one to act on. */
const TREND_FILL: Record<DirectionThreat["trend"], string> = {
  closer: "fill-rose-500",
  away: "fill-sky-400",
  steady: "fill-amber-400",
  unknown: "fill-muted-foreground",
};

const TREND_TEXT: Record<DirectionThreat["trend"], string> = {
  closer: "text-rose-300",
  away: "text-sky-300",
  steady: "text-amber-200",
  unknown: "text-muted-foreground",
};

const CARDINALS = [
  { label: "N", bearing: 0 },
  { label: "E", bearing: 90 },
  { label: "S", bearing: 180 },
  { label: "W", bearing: 270 },
];

const RING_LABELS: { band: "near" | "medium"; key: MessageKey }[] = [
  { band: "near", key: "direction.ring300" },
  { band: "medium", key: "direction.ring1k" },
];

/** You at the centre, north up; each drone a dot at its bearing and distance band, with a trend arrow. */
const CompassRose: FC<{ threats: DirectionThreat[] }> = ({ threats }) => {
  const { t } = useT();
  const placed = threats.filter((threat) => threat.bearing_deg !== null && RING[threat.distance_band] !== null);
  return (
    <svg viewBox="-1.25 -1.25 2.5 2.5" role="img" aria-label={t("direction.roseLabel")} className="mx-auto block h-auto w-full max-w-[320px]">
      <defs>
        <marker id="dir-arrow" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" className="fill-foreground/80" />
        </marker>
      </defs>
      {[RING.near!, RING.medium!, RING.far!].map((radius) => (
        <circle key={radius} r={radius} className="fill-none stroke-foreground/20" strokeWidth={0.008} />
      ))}
      <line x1={-1} y1={0} x2={1} y2={0} className="stroke-foreground/10" strokeWidth={0.006} />
      <line x1={0} y1={-1} x2={0} y2={1} className="stroke-foreground/10" strokeWidth={0.006} />
      {CARDINALS.map(({ label, bearing }) => {
        const p = compassPoint(bearing, 1.12);
        return (
          <text key={label} x={p.x} y={p.y} textAnchor="middle" dominantBaseline="central" className="fill-muted-foreground font-mono" fontSize={0.09}>
            {label}
          </text>
        );
      })}
      {RING_LABELS.map(({ band, key }) => (
        <text key={band} x={0.02} y={-RING[band]! + 0.06} className="fill-muted-foreground" fontSize={0.065}>
          {t(key)}
        </text>
      ))}
      <circle r={0.04} className="fill-foreground" />
      <text y={0.13} textAnchor="middle" className="fill-foreground" fontSize={0.07}>
        {t("direction.you")}
      </text>
      {placed.map((threat, index) => {
        const radius = RING[threat.distance_band]!;
        const dot = compassPoint(threat.bearing_deg!, radius);
        // Toward you when getting closer, outward when moving away.
        const toward = threat.trend === "closer" ? -0.16 : threat.trend === "away" ? 0.16 : 0;
        const tip = compassPoint(threat.bearing_deg!, radius + toward);
        return (
          <g key={`${threat.band}-${index}`}>
            {toward !== 0 && (
              <line
                x1={dot.x}
                y1={dot.y}
                x2={tip.x}
                y2={tip.y}
                className="stroke-foreground/80"
                strokeWidth={0.015}
                markerEnd="url(#dir-arrow)"
              />
            )}
            <circle cx={dot.x} cy={dot.y} r={0.055} className={cn(TREND_FILL[threat.trend], "stroke-background")} strokeWidth={0.015}>
              <title>{`${threat.protocol} (${threat.band}): ${rowText(threat)}`}</title>
            </circle>
          </g>
        );
      })}
    </svg>
  );
};

/** The RF expert page's simulated direction panel (Juan Maddela's direction-sim). */
export const DirectionPanel: FC = () => {
  const { t } = useT();
  const summary = useDirection();

  return (
    <section aria-label={t("direction.title")} className="bg-card border-border flex min-h-0 flex-col rounded-xl border">
      <header className="border-border flex h-10 shrink-0 items-center gap-2 border-b px-4">
        <CompassIcon aria-hidden className="text-muted-foreground size-3.5" />
        <h2 className="text-muted-foreground font-mono text-[11px] font-medium tracking-wider uppercase">{t("direction.title")}</h2>
      </header>
      <p role="note" className="flex items-start gap-2 border-b border-amber-400/30 bg-amber-400/10 px-4 py-2 text-xs text-amber-200">
        <TriangleAlertIcon aria-hidden className="mt-0.5 size-3.5 shrink-0" />
        {t("direction.banner")}
      </p>
      {summary === null ? (
        <p className="text-muted-foreground px-4 py-4 text-sm">{t("direction.loading")}</p>
      ) : !summary.available ? (
        <p className="text-muted-foreground px-4 py-4 text-sm">
          {t("direction.off")} <code className="font-mono text-xs">python -m sim.field_demo</code>
        </p>
      ) : (
        <div className="grid gap-4 p-4 md:grid-cols-[minmax(0,320px)_minmax(0,1fr)]">
          <CompassRose threats={summary.threats} />
          {summary.threats.length === 0 ? (
            <p className="text-muted-foreground text-sm">{t("direction.none")}</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {summary.threats.map((threat, index) => (
                <li key={`${threat.band}-${index}`} className="bg-muted/40 rounded-lg px-3 py-2.5 text-sm">
                  <p className="flex flex-wrap items-baseline gap-x-2">
                    <span className="font-medium" lang="en">
                      {threat.protocol}
                    </span>
                    <span className="text-muted-foreground text-xs">{threat.band}</span>
                  </p>
                  <p className={cn("mt-0.5", TREND_TEXT[threat.trend])} lang="en">
                    {rowText(threat)}
                    {threat.bearing_deg !== null && <span className="text-muted-foreground"> · {threat.bearing_deg}°</span>}
                  </p>
                  <p className="text-muted-foreground mt-1 text-xs" lang="en">
                    {t("direction.located")} {threat.how_located}
                    {threat.uncertainty_m !== null && ` · ±${threat.uncertainty_m} m`}
                  </p>
                  {threat.first_step && (
                    <p className="mt-1 text-xs">
                      <span className="text-muted-foreground">{t("risk.first")}</span>
                      <span lang="en">{threat.first_step}</span>
                    </p>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
};
