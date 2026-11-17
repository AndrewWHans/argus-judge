"use client";

import { useEffect, useId, useRef, useState, type FC } from "react";
import { ActivityIcon } from "lucide-react";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import type { ClassifierInfo, RadioStatus, ReliabilityTier } from "@/hooks/use-analysis";
import { translateClass, useT, type MessageKey } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** Green well tested, amber limited, grey not tested (and grey when the classifier was unsure). */
const TIER_STYLE: Record<ReliabilityTier | "unsure", { dot: string; chip: string }> = {
  well_tested: { dot: "bg-emerald-500", chip: "border-emerald-500/40 text-emerald-300" },
  limited: { dot: "bg-amber-400", chip: "border-amber-400/40 text-amber-200" },
  not_tested: { dot: "bg-zinc-400", chip: "border-zinc-400/40 text-zinc-300" },
  unsure: { dot: "bg-zinc-400", chip: "border-zinc-400/40 text-zinc-300" },
};
// Least reliable first: a tile's chip shows its least reliable class.
const TIER_ORDER: (ReliabilityTier | "unsure")[] = ["not_tested", "unsure", "limited", "well_tested"];

const RADIO_STYLE: Record<RadioStatus, string> = {
  supported: "bg-emerald-500",
  partial: "bg-amber-400",
  not_supported: "bg-rose-500",
};

const tierOf = (info: ClassifierInfo) => info.tier ?? "unsure";
const tierLabel = (tier: ReliabilityTier | "unsure"): MessageKey => (tier === "unsure" ? "tier.unsure" : `tier.${tier}`);

/** One entry per class among these signals, least reliable first. */
export function classesIn(infos: (ClassifierInfo | undefined)[]): ClassifierInfo[] {
  const byClass = new Map<string, ClassifierInfo>();
  for (const info of infos) if (info && !byClass.has(info.signal_class)) byClass.set(info.signal_class, info);
  return [...byClass.values()].sort((a, b) => TIER_ORDER.indexOf(tierOf(a)) - TIER_ORDER.indexOf(tierOf(b)));
}

/**
 * "How sure?" on a report tile: the least reliable classifier class among the tile's signals.
 * Tap for the plain-English note per class (and the radio check when the sample rate is known).
 */
export const HowSureChip: FC<{ infos: ClassifierInfo[] }> = ({ infos }) => {
  const { t, language } = useT();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => event.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", escape);
    };
  }, [open]);

  if (!infos.length) return null;
  const worst = tierOf(infos[0]);
  // Demo files carry sample classes by band; real classifier output has no source.
  const sample = infos.some((info) => info.source === "placeholder");
  return (
    <div ref={root} className="relative flex flex-col items-start gap-0.5">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
        className={cn(
          "focus-visible:ring-ring/50 flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[11px] leading-tight outline-none focus-visible:ring-2",
          TIER_STYLE[worst].chip,
        )}
      >
        <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", TIER_STYLE[worst].dot)} />
        <span>{t("health.howSure")}</span>
        <span className="text-muted-foreground">· {t(tierLabel(worst))}</span>
      </button>
      {sample && <span className="text-muted-foreground px-1 text-[10px] italic">{t("health.sample")}</span>}
      {open && (
        <div
          id={panelId}
          role="dialog"
          aria-label={t("health.howSure")}
          className="bg-popover text-popover-foreground absolute top-full left-0 z-20 mt-1 flex w-72 max-w-[80vw] flex-col gap-2 rounded-lg border p-3 text-xs shadow-md"
        >
          {infos.map((info) => (
            <div key={info.signal_class}>
              <p className="flex items-center gap-1.5 font-medium">
                <span aria-hidden className={cn("size-1.5 rounded-full", TIER_STYLE[tierOf(info)].dot)} />
                {translateClass(info.signal_class, info.name, language)}
                <span className="text-muted-foreground font-normal">· {t(tierLabel(tierOf(info)))}</span>
              </p>
              <p lang="en" className="text-muted-foreground mt-0.5 leading-relaxed">
                {info.note}
              </p>
              {info.compatibility && (
                <p className="mt-0.5 leading-relaxed">
                  <span className="text-muted-foreground">
                    {t("health.radioCheck", { rate: info.compatibility.sample_rate_hz / 1e6 })}{" "}
                  </span>
                  {t(`radio.${info.compatibility.status}`)}.{" "}
                  <span lang="en" className="text-muted-foreground">
                    {info.compatibility.reason}
                  </span>
                </p>
              )}
            </div>
          ))}
          {sample && <p className="text-muted-foreground italic">{t("health.sampleExplain")}</p>}
          {language !== "en" && <p className="text-muted-foreground italic">{t("report.detailsInEnglish")}</p>}
        </div>
      )}
    </div>
  );
};

type ReliabilityClass = {
  name: string;
  test_recordings: number;
  tier: ReliabilityTier;
  tier_recall: number | null;
  recordings: { real: number; synthetic: number };
  note: string;
  /** Set by scripts/build_reliability.py when training data lacks an open licence. */
  licence_warning?: { text: string; datasets: string[]; issues?: Record<string, string> };
};

type ModelHealthData = {
  reliability: { classes: Record<string, ReliabilityClass> };
  radios: {
    radios: { id: string; name: string; sample_rate_hz: number }[];
    signal_bandwidth_hz: Record<string, { text: string }>;
    compatibility: Record<string, Record<string, { status: RadioStatus; reason: string }>>;
  };
};

/** "Model health": every class with how well it was tested, and a radio picker showing what works. */
export const ModelHealthButton: FC = () => {
  const { t, language } = useT();
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<ModelHealthData | null>(null);
  const [failed, setFailed] = useState(false);
  const [radio, setRadio] = useState<string | null>(null);

  useEffect(() => {
    if (!open || data) return;
    let cancelled = false;
    fetch("/api/pipeline/model-health")
      .then((res) => (res.ok ? res.json() : null))
      .then((payload: ModelHealthData | null) => {
        if (cancelled) return;
        if (payload?.reliability) {
          setData(payload);
          setRadio((current) => current ?? payload.radios.radios[0]?.id ?? null);
        } else setFailed(true);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [open, data]);

  const classes = data ? Object.entries(data.reliability.classes) : [];
  const chosen = data?.radios.radios.find((item) => item.id === radio);

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger className="text-muted-foreground hover:text-foreground focus-visible:ring-ring/50 flex items-center gap-1.5 self-start rounded text-xs underline-offset-2 outline-none hover:underline focus-visible:ring-2">
        <ActivityIcon aria-hidden className="size-3.5" />
        {t("health.open")}
      </DialogTrigger>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t("health.open")}</DialogTitle>
          <DialogDescription>{t("health.intro")}</DialogDescription>
        </DialogHeader>

        {failed && <p className="text-sm text-rose-400">{t("health.unavailable")}</p>}

        {data && (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-start text-xs">
                <thead className="text-muted-foreground">
                  <tr className="border-b">
                    <th scope="col" className="py-1.5 pe-3 text-start font-medium">{t("health.class")}</th>
                    <th scope="col" className="py-1.5 pe-3 text-start font-medium">{t("health.howSure")}</th>
                    <th scope="col" className="py-1.5 pe-3 text-end font-medium">{t("health.recordings")}</th>
                    <th scope="col" className="py-1.5 pe-3 text-end font-medium">{t("health.recognised")}</th>
                    <th scope="col" className="py-1.5 text-start font-medium">{t("health.data")}</th>
                  </tr>
                </thead>
                <tbody>
                  {classes.map(([id, entry]) => (
                    <tr key={id} className="border-b align-top last:border-0">
                      <th scope="row" className="py-2 pe-3 text-start font-medium">
                        {translateClass(id, entry.name, language)}
                        <p lang="en" className="text-muted-foreground mt-0.5 font-normal leading-relaxed">
                          {entry.note}
                        </p>
                        {entry.licence_warning && (
                          <p
                            className="mt-0.5 font-normal text-amber-300"
                            title={[
                              entry.licence_warning.datasets.join(", "),
                              ...Object.values(entry.licence_warning.issues ?? {}),
                            ].join(" · ")}
                          >
                            {t("health.licenceWarning")}
                          </p>
                        )}
                      </th>
                      <td className="py-2 pe-3 whitespace-nowrap">
                        <span className="flex items-center gap-1.5">
                          <span aria-hidden className={cn("size-2 rounded-full", TIER_STYLE[entry.tier].dot)} />
                          {t(`tier.${entry.tier}`)}
                        </span>
                      </td>
                      <td className="py-2 pe-3 text-end tabular-nums">{entry.test_recordings}</td>
                      <td className="py-2 pe-3 text-end whitespace-nowrap tabular-nums">
                        {entry.tier_recall === null ? "–" : t("health.inHundred", { n: Math.round(entry.tier_recall * 100) })}
                      </td>
                      <td className="py-2 whitespace-nowrap">
                        {t("health.dataValue", { real: entry.recordings.real, synthetic: entry.recordings.synthetic })}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <fieldset className="flex flex-col gap-2">
              <legend className="mb-1 text-sm font-medium">{t("health.pickRadio")}</legend>
              <div className="flex flex-wrap gap-2">
                {data.radios.radios.map((item) => (
                  <label
                    key={item.id}
                    className={cn(
                      "has-[:focus-visible]:ring-ring/50 cursor-pointer rounded-full border px-3 py-1 text-xs has-[:focus-visible]:ring-2",
                      radio === item.id ? "border-foreground bg-foreground text-background" : "hover:bg-muted/60",
                    )}
                  >
                    <input
                      type="radio"
                      name="model-health-radio"
                      value={item.id}
                      checked={radio === item.id}
                      onChange={() => setRadio(item.id)}
                      className="sr-only"
                    />
                    {item.name} · {t("health.rate", { rate: item.sample_rate_hz / 1e6 })}
                  </label>
                ))}
              </div>
              {chosen && (
                <ul aria-live="polite" className="flex flex-col gap-1.5 text-xs">
                  {Object.entries(data.radios.compatibility).map(([id, perRadio]) => {
                    const check = perRadio[chosen.id];
                    if (!check) return null;
                    return (
                      <li key={id} className="bg-muted/40 rounded-md px-3 py-2">
                        <p className="flex flex-wrap items-center gap-x-2">
                          <span aria-hidden className={cn("size-2 rounded-full", RADIO_STYLE[check.status])} />
                          <span className="font-medium">
                            {translateClass(id, data.reliability.classes[id]?.name, language)}
                          </span>
                          <span>{t(`radio.${check.status}`)}</span>
                          <span className="text-muted-foreground ms-auto">
                            {t("health.width", { width: data.radios.signal_bandwidth_hz[id]?.text ?? "?" })}
                          </span>
                        </p>
                        <p lang="en" className="text-muted-foreground mt-0.5 leading-relaxed">
                          {check.reason}
                        </p>
                      </li>
                    );
                  })}
                </ul>
              )}
            </fieldset>
            {language !== "en" && (
              <p className="text-muted-foreground text-xs italic">{t("report.detailsInEnglish")}</p>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
};
