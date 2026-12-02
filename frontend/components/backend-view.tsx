"use client";

import { DownloadIcon } from "lucide-react";
import { useEffect, useState, type FC, type ReactNode } from "react";

import type { Tone } from "@/lib/air-view";
import {
  ISSUE_TONE,
  percent,
  placeResults,
  RADIO_TONE,
  rate,
  reliabilityCsv,
  TIER_TONE,
  type ModelHealth,
} from "@/lib/backend-view";
import { useT } from "@/lib/i18n";

import styles from "./data-page.module.css";

const cx = (...names: (string | false | undefined)[]) => names.filter(Boolean).join(" ");

const Chip: FC<{ tone: Tone; children: ReactNode }> = ({ tone, children }) => (
  <span className={cx(styles.chip, styles[tone])}>{children}</span>
);

const Panel: FC<{ title: string; explain?: string; children: ReactNode }> = ({ title, explain, children }) => (
  <section className={styles.panel} aria-label={title}>
    <h3 className={styles.panelHead}>{title}</h3>
    {explain && <p className={styles.panelExplain}>{explain}</p>}
    {children}
  </section>
);

type Load = { status: "loading" | "failed" } | { status: "ready"; data: ModelHealth };

/** GET /model-health: the reliability file for the classifier the demo uses, radios and known gaps. */
function useModelHealth(): Load {
  const [state, setState] = useState<Load>({ status: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/pipeline/model-health", { signal: controller.signal })
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(String(res.status)))))
      .then((data: ModelHealth) => setState({ status: "ready", data }))
      .catch(() => {
        if (!controller.signal.aborted) setState({ status: "failed" });
      });
    return () => controller.abort();
  }, []);
  return state;
}

function download(name: string, type: string, body: string) {
  const url = URL.createObjectURL(new Blob([body], { type }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

/** Per class: how far to trust it, in the lab and at places it never trained on, and on which radio. */
const TrustTable: FC<{ data: ModelHealth }> = ({ data }) => {
  const { t } = useT();
  const radio = data.reliability.model.radio;
  return (
    <div className={styles.tableWrap}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">{t("col.signal")}</th>
            <th scope="col">{t("col.reliability")}</th>
            <th scope="col">{t("col.labClean")}</th>
            <th scope="col">{t("col.labStress")}</th>
            <th scope="col">{t("col.newPlaces")}</th>
            <th scope="col">{t("col.confused")}</th>
            <th scope="col">{t("col.works")}</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(data.reliability.classes).map(([id, entry]) => {
            const works = data.radios.compatibility[id]?.[radio.id];
            const confused = entry.most_confused_with;
            const confusedName = confused ? (data.reliability.classes[confused.label]?.name ?? confused.label) : null;
            return (
              <tr key={id}>
                <th scope="row" lang="en">
                  {entry.name}
                </th>
                <td>
                  <Chip tone={TIER_TONE[entry.tier]}>{t(`tier.${entry.tier}`)}</Chip>
                </td>
                <td className={styles.numCell}>
                  {entry.lab ? percent(entry.lab.clean_accuracy) : "–"}
                  {entry.lab && <span className={styles.cellSub}>{t("backend.windows", { n: entry.lab.clean_windows })}</span>}
                </td>
                <td className={styles.numCell}>
                  {entry.lab ? percent(entry.lab.stress_accuracy) : "–"}
                  {entry.lab && <span className={styles.cellSub}>{t("backend.windows", { n: entry.lab.stress_windows })}</span>}
                </td>
                <td>
                  {entry.places.length ? (
                    entry.places.map((place) => (
                      <span key={place.place} className={styles.cellSub} lang="en">
                        {place.place}: {percent(place.with_other_places)} ({place.detections})
                      </span>
                    ))
                  ) : (
                    <span className={styles.muted}>{t("backend.notAtPlace")}</span>
                  )}
                </td>
                <td lang="en">
                  {confused ? (
                    <>
                      {confusedName}
                      <span className={styles.cellSub}>{t("backend.confusedCount", { k: confused.count, n: confused.of })}</span>
                    </>
                  ) : (
                    <span className={styles.muted}>{t("backend.none")}</span>
                  )}
                </td>
                <td>{works && <Chip tone={RADIO_TONE[works.status]}>{t(`radio.${works.status}`)}</Chip>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
};

/** Each place the model never trained on, worst first. */
const PlacesTable: FC<{ data: ModelHealth }> = ({ data }) => {
  const { t } = useT();
  return (
    <div className={styles.tableWrap}>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">{t("col.place")}</th>
            <th scope="col">{t("col.signal")}</th>
            <th scope="col">{t("col.detections")}</th>
            <th scope="col">{t("col.labOnly")}</th>
            <th scope="col">{t("col.withPlaces")}</th>
          </tr>
        </thead>
        <tbody>
          {placeResults(data.reliability.classes).map((place) => (
            <tr key={`${place.place}-${place.class}`}>
              <th scope="row" lang="en">
                {place.place}
              </th>
              <td lang="en">{data.reliability.classes[place.class]?.name ?? place.label}</td>
              <td className={styles.numCell}>{place.detections.toLocaleString()}</td>
              <td className={styles.numCell}>{percent(place.lab_only)}</td>
              <td className={styles.numCell}>
                <Chip tone={place.with_other_places >= 0.85 ? "ok" : place.with_other_places >= 0.6 ? "warn" : "bad"}>
                  {percent(place.with_other_places)}
                </Chip>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
};

const Body: FC<{ data: ModelHealth }> = ({ data }) => {
  const { t } = useT();
  const { model, headline, datasets, previous_model: previous } = data.reliability;
  const issues = data.known_issues;

  return (
    <>
      <Panel title={t("backend.trust")} explain={t("backend.trustExplain")}>
        <p className={styles.headlineText}>
          {t("backend.verdict", { clean: percent(headline.lab_clean_accuracy), stress: percent(headline.lab_stress_accuracy) })}
        </p>
        <p className={styles.headlineExplain}>
          {t("backend.threshold", { threshold: model.threshold })} {t("backend.caveat")}
        </p>
        <TrustTable data={data} />
      </Panel>

      <Panel
        title={t("backend.places")}
        explain={t("backend.placesExplain", { n: headline.room_detections.toLocaleString(), date: headline.date })}
      >
        <PlacesTable data={data} />
      </Panel>

      <div className={styles.grid}>
        <Panel title={t("backend.radios")}>
          <ul className={styles.list}>
            {data.radios.radios.map((radio) => (
              <li key={radio.id} className={styles.row}>
                <span className={styles.rowMain}>
                  <span className={styles.rowName}>{radio.name}</span>
                  <span className={styles.rowSub}>{t("backend.radioOnly", { radio: radio.name, rate: rate(radio.sample_rate_hz) })}</span>
                </span>
                <Chip tone="ok">{rate(radio.sample_rate_hz)}</Chip>
              </li>
            ))}
          </ul>
        </Panel>

        <Panel title={t("backend.sources")} explain={t("backend.sourcesExplain")}>
          <ul className={styles.list}>
            {datasets.map((source) => (
              <li key={source.id} className={cx(styles.row, styles.rowTop)}>
                <span className={styles.rowMain}>
                  <span className={styles.rowName} lang="en">
                    {source.name}
                  </span>
                  <span className={styles.rowSub} lang="en">
                    {source.what}
                  </span>
                  <span className={styles.rowSub}>
                    {t(`kind.${source.real_or_simulated}`)} · <span lang="en">{source.licence}</span>
                  </span>
                  {source.note && (
                    <span className={styles.rowSub} lang="en">
                      {source.note}
                    </span>
                  )}
                </span>
                <Chip tone={source.open_licence ? "ok" : "warn"}>{t(`kind.${source.real_or_simulated}`)}</Chip>
              </li>
            ))}
          </ul>
        </Panel>
      </div>

      {issues && (
        <Panel title={t("backend.issues")} explain={t("backend.issuesExplain", { source: issues.source })}>
          <ul className={styles.list}>
            {issues.issues.map((issue) => (
              <li key={issue.id} className={cx(styles.row, styles.rowTop)}>
                <span className={styles.rowMain}>
                  <span className={styles.rowName} lang="en">
                    {issue.title}
                  </span>
                  <span className={styles.rowSub} lang="en">
                    {issue.detail}
                  </span>
                  <span className={styles.rowSub}>
                    <span className={styles.fixLabel}>{t("backend.fix")}</span>
                    <span lang="en">{issue.fix}</span>
                  </span>
                </span>
                <Chip tone={ISSUE_TONE[issue.status]}>{t(`issue.${issue.status}`)}</Chip>
              </li>
            ))}
          </ul>
        </Panel>
      )}

      {previous && (
        <p className={styles.note}>
          <strong>{t("backend.previous")}</strong>{" "}
          <span lang="en">
            {t("backend.previousText", {
              name: previous.name,
              pct: percent(previous.window_accuracy),
              n: (previous.test_windows ?? 0).toLocaleString(),
            })}{" "}
            {previous.note}
          </span>
        </p>
      )}

      <div className={styles.footer}>
        <span className={styles.muted} lang="en">
          {model.name} · {model.path}
        </span>
        <span className={styles.footerButtons}>
          <button
            type="button"
            className={styles.back}
            onClick={() => download("argus-reliability.csv", "text/csv", reliabilityCsv(data))}
          >
            <DownloadIcon aria-hidden size={16} />
            {t("backend.csv")}
          </button>
          <button
            type="button"
            className={styles.back}
            onClick={() => download("argus-reliability.json", "application/json", JSON.stringify(data, null, 2))}
          >
            <DownloadIcon aria-hidden size={16} />
            {t("backend.json")}
          </button>
        </span>
      </div>
    </>
  );
};

/**
 * The reliability assessment and the data sources check for the classifier the demo uses
 * (models/signal-classifier/, Gabriel's room-trained model).
 */
export const BackendView: FC = () => {
  const { t } = useT();
  const state = useModelHealth();
  if (state.status !== "ready") {
    return <p className={styles.empty}>{t(state.status === "loading" ? "backend.loading" : "backend.unavailable")}</p>;
  }
  return <Body data={state.data} />;
};
