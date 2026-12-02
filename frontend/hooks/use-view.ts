"use client";

import { create } from "zustand";

import { searchForView, viewFromSearch, type View } from "@/lib/view-url";

export type { View } from "@/lib/view-url";

/**
 * Which page fills the screen under the navigation bar. It follows the URL (/, /?view=rf,
 * /?view=data), so a page can be bookmarked and Back works.
 */
export const useView = create<{
  view: View;
  setView: (view: View) => void;
  /** Read the page from the URL; called once in the browser, and on Back and Forward. */
  restore: () => void;
}>((set) => ({
  view: "overview",
  setView: (view) => {
    set({ view });
    if (typeof window === "undefined") return;
    const next = `${window.location.pathname}${searchForView(view, window.location.search)}`;
    if (next !== `${window.location.pathname}${window.location.search}`) window.history.pushState(null, "", next);
  },
  restore: () => set({ view: viewFromSearch(window.location.search) }),
}));
