"use client";

import { create } from "zustand";

/** Which page fills the main area: the scan and chat, or the Data page. Not remembered across reloads. */
export type View = "scan" | "data";

export const useView = create<{ view: View; setView: (view: View) => void }>((set) => ({
  view: "scan",
  setView: (view) => set({ view }),
}));
