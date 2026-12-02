"use client";

import { create } from "zustand";

/** The chat side panel: closed, open on the right, or expanded to the whole screen. */
type ChatPanelState = {
  open: boolean;
  expanded: boolean;
  show: () => void;
  close: () => void;
  toggleExpanded: () => void;
};

export const useChatPanel = create<ChatPanelState>((set, get) => ({
  open: false,
  expanded: false,
  show: () => set({ open: true }),
  close: () => set({ open: false, expanded: false }),
  toggleExpanded: () => set({ expanded: !get().expanded, open: true }),
}));
