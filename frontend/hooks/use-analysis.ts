"use client";

import { create } from "zustand";

import { currentProfile, siteAnswers } from "@/hooks/use-profile";
import { readFile, scanInputs, type AddedFile, type LayaRole, type ScanSource } from "@/lib/laya-files";
import type { RiskSummary } from "@/lib/risk";

export type SiteGroup = "needs_review" | "unknown" | "expected";

/** The site check as a picture-ready report (pipeline/context.py build_site_report). */
export type SiteReport = {
  site: string;
  verdict: "review" | "unknown" | "normal";
  headline: string;
  explain: string;
  counts: Record<SiteGroup, number>;
  total: number;
  kinds: { kind: string; count: number; worst: SiteGroup }[];
  flagged: {
    id: string;
    group: SiteGroup;
    title: string;
    kind: string;
    reason: string;
    check_next: string;
    protected: boolean;
    /** Where it was heard and the band it matched (pipeline/lookup.py check); absent in older results. */
    frequency_hz?: number | null;
    band?: string | null;
    /** Only on signals the classifier labelled (pipeline/context.py classifier_info). */
    classifier?: ClassifierInfo;
  }[];
  more_flagged: number;
  /** Every signal, worst first, for the category buttons. */
  signals: SiteReport["flagged"];
  questions: string[];
  /** A scene's jamming assessment, when flagged: the verdict is then "Possible jamming". */
  jamming?: JammingAssessment;
  /** The scan as risk levels (pipeline/risk.py): the report's order, counts and scan log. */
  risk?: RiskSummary | null;
};

export type ReliabilityTier = "well_tested" | "limited" | "not_tested";
export type RadioStatus = "supported" | "partial" | "not_supported";

/** How far to trust the classifier's class for one signal (pipeline/reliability.py describe). */
export type ClassifierInfo = {
  signal_class: string;
  name?: string;
  tier: ReliabilityTier | null;
  note: string;
  compatibility?: { sample_rate_hz: number; radio: string | null; status: RadioStatus; reason: string };
  /** "placeholder" for the demo files' sample classes; absent for real classifier output. */
  source?: string;
};

export type JammingAssessment = {
  flagged: boolean;
  reason: string;
  noise_rise_db?: number;
  expected_missing?: string[];
};

/** The built-in scenes the Scan button can play (SCENES in pipeline/server.py). */
export const SCENES = ["campus", "normal", "drone", "jamming"] as const;
export type SceneName = (typeof SCENES)[number];
const SCENE_STORAGE_KEY = "argus.scene";

export type AnalysisSummary = {
  knowledge_name: string;
  data_name: string;
  observations: number;
  total_rows: number;
  /** Index of the first classified row. Zero means the run started at the first row. */
  row_offset: number;
  questions: {
    name: string;
    instructions: string;
    counts: Record<string, number>;
  }[];
  low_confidence: number;
  seconds: number;
  /** Present when the site check ran. */
  site_check?: Record<SiteGroup, number>;
  site_report?: SiteReport | null;
  /** Set when the result came from the Scan button's built-in scene. */
  scene?: { name?: string; title: string; badge: string };
  /** Which site and reference files the site check used (pipeline/server.py _provenance). */
  provenance?: {
    site: { name: string; latitude?: number; longitude?: number; radius_km?: number; frequency_list?: string };
    versions: { band_table: string; site_profile: string; model: string };
  } | null;
  /** The role the site check used (user_profiles.json id); null for a run without one. */
  profile?: string | null;
  /** The sign-in answers that picked the site and frequency list (site type, region). */
  setup?: Record<string, string>;
  /** Files added in the app that this result includes (POST /scan). */
  added?: { recordings: string[]; knowledge: string[]; emitters: string[]; known_emitters: number };
};

export type AnalysisError = { message: string; field: LayaRole | null };

type AnalysisState = {
  /** Laya is classifying; the chat model is unloaded until it finishes. */
  running: boolean;
  /** The classification the chat currently answers from, if any. */
  summary: AnalysisSummary | null;
  error: AnalysisError | null;
  /** The Scan page's pipeline view is on screen: from the click until the result, and at least SCAN_MIN_MS. */
  scanning: boolean;
  /**
   * Show the result instead of the Scan page. Starts false on every page load, even when the
   * Laya service still holds an earlier result, and lasts only for this page session.
   */
  showResult: boolean;
  /** How long the scan view stays up at least, from the scene's pace and log (components/scan-hero.tsx). */
  scanMinMs: number;
  setScanMinMs: (ms: number) => void;
  /** Play the last scan's pipeline view again, without running Laya. */
  replay: () => Promise<void>;
  /** The scene the Scan button plays, picked in Demo controls and remembered in this browser. */
  scene: SceneName;
  setScene: (scene: SceneName) => void;
  /** Read the remembered scene; called once in the browser, after the first render. */
  restoreScene: () => void;
  /**
   * Files added in the app ("Use a recording instead", "Add data"): recordings, Laya question
   * files and lists of known emitters. They go with every scan until removed.
   */
  files: AddedFile[];
  addFiles: (files: FileList | File[]) => void;
  removeFile: (id: string) => void;
  /** What a scan plays: the demo scene (plus any added files), or only the added recordings. */
  source: ScanSource;
  /** Scan with Laya and the site check, then show the report. Defaults to the last source. */
  scan: (source?: ScanSource) => Promise<boolean>;
  /** The "See last result" link: show a result left from an earlier run. */
  showLastResult: () => void;
  clear: () => Promise<void>;
  refresh: () => Promise<void>;
  /** Read the pipeline once, without scheduling another read. */
  sync: () => Promise<void>;
};

export const ANALYSIS_POLL_MS = 2000;
/**
 * The scan view stays on screen at least this long until the scene says how long its replay
 * takes (scanMinMs), so a fast result never cuts it short.
 */
export const SCAN_MIN_MS = 18000;

async function pullAnalysis(set: (partial: Partial<AnalysisState>) => void): Promise<boolean> {
  const res = await fetch("/api/pipeline/context").catch(() => null);
  if (!res?.ok) return false;
  const payload = await res.json().catch(() => null);
  if (!payload) return false;
  set({
    running: payload.running === true,
    summary: payload.active ? payload.summary : null,
  });
  return payload.running === true;
}

/** Shared by the Scan page and the report, which start scans, and the thread, which reflects them. */
export const useAnalysis = create<AnalysisState>((set, get) => {
  /** POST to the Laya service and make the answer the current result. */
  const submit = async (path: "scan", makeBody: () => Promise<object>) => {
    if (get().running) return false;
    set({ running: true, error: null });
    try {
      const res = await fetch(`/api/pipeline/${path}`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        // The signed-in role changes what the site check expects (a ship hears marine bands).
        body: JSON.stringify({ ...(await makeBody()), profile: currentProfile()?.id ?? null, setup: siteAnswers() }),
      });
      const payload = await res.json().catch(() => null);
      if (!res.ok || !payload?.summary) {
        set({
          running: false,
          error: {
            message: payload?.error ?? `The Laya service answered ${res.status}.`,
            field: payload?.field ?? null,
          },
        });
        return false;
      }
      set({ running: false, summary: payload.summary });
      return true;
    } catch {
      set({
        running: false,
        error: { message: "Could not reach the dashboard server.", field: null },
      });
      return false;
    }
  };

  return {
  running: false,
  summary: null,
  error: null,
  scanning: false,
  showResult: false,
  scanMinMs: SCAN_MIN_MS,
  setScanMinMs: (ms) => set({ scanMinMs: ms }),
  replay: async () => {
    if (get().running || get().scanning || !get().summary) return;
    set({ scanning: true, showResult: false });
    await new Promise((resolve) => setTimeout(resolve, get().scanMinMs));
    set({ scanning: false, showResult: true });
  },
  scene: "campus",
  setScene: (scene) => {
    set({ scene });
    try {
      window.localStorage.setItem(SCENE_STORAGE_KEY, scene);
    } catch {
      // Private windows and blocked storage: the choice lasts until the page reloads.
    }
  },
  restoreScene: () => {
    try {
      const saved = window.localStorage.getItem(SCENE_STORAGE_KEY);
      if (SCENES.includes(saved as SceneName)) set({ scene: saved as SceneName });
    } catch {
      // Storage unavailable: stay on the campus sample.
    }
  },

  files: [],
  addFiles: (list) => {
    const added = Array.from(list).map((file) => ({ id: crypto.randomUUID(), name: file.name, text: null, check: null, file }));
    if (added.length === 0) return;
    set({ files: [...get().files, ...added.map(({ file: _file, ...item }) => item)] });
    for (const item of added) {
      void readFile(item.file).then(({ text, check }) =>
        set({ files: get().files.map((file) => (file.id === item.id ? { ...file, text, check } : file)) }),
      );
    }
  },
  removeFile: (id) => set({ files: get().files.filter((file) => file.id !== id) }),
  source: "scene",

  scan: async (source = get().source) => {
    if (get().running || get().scanning) return false;
    const started = Date.now();
    set({ scanning: true, showResult: false, source });
    const ok = await submit("scan", async () => scanInputs(source, get().scene, get().files));
    const left = get().scanMinMs - (Date.now() - started);
    if (left > 0) await new Promise((resolve) => setTimeout(resolve, left));
    set({ scanning: false, showResult: ok });
    return ok;
  },

  showLastResult: () => {
    if (get().summary) set({ showResult: true });
  },

  clear: async () => {
    set({ summary: null, error: null, showResult: false });
    await fetch("/api/pipeline/context", { method: "DELETE" }).catch(() => undefined);
  },

  // Picks up a classification that outlived a page reload, or is still going.
  refresh: async () => {
    if (await pullAnalysis(set)) setTimeout(() => void get().refresh(), ANALYSIS_POLL_MS);
  },

  sync: async () => {
    await pullAnalysis(set);
  },
  };
});
