"use client";

import { create } from "zustand";

import { readFile, type AddedFile } from "@/lib/added-files";

/**
 * Files added in the app ("Add data"): lists of the site's known emitters. They go with every
 * live request (POST /live/start and /live/role) until removed, for this page session.
 */
export const useAddedFiles = create<{
  files: AddedFile[];
  addFiles: (files: FileList | File[]) => void;
  removeFile: (id: string) => void;
}>((set, get) => ({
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
}));
