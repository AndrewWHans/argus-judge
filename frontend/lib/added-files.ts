/**
 * Tells what a file added in the app is, from its contents. The app takes one kind: a list of
 * the site's known emitters (authorised devices), as JSON or CSV, which the live report then
 * counts as normal. This only labels the file; the Argus service does the real checks
 * (pipeline/uploads.py). Pure, tested in added-files.test.ts.
 */

export type FileRole = "emitters";

export type FileCheck =
  | { ok: true; role: FileRole; count: number }
  | { ok: false; reason: "empty" | "invalid" | "unknown" | "too_big"; message?: string };

// The proxy caps a request at 5 MB once the files are wrapped in JSON.
export const MAX_FILE_BYTES = 2 * 1024 * 1024;

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const EMITTER_KEYS = ["low_mhz", "high_mhz", "frequency_mhz"];
const isEmitter = (value: unknown) =>
  isObject(value) && "name" in value && !("center_frequency_hz" in value) && EMITTER_KEYS.some((key) => key in value);

function rowsCheck(rows: unknown[]): FileCheck {
  if (rows.length > 0 && rows.every(isEmitter)) return { ok: true, role: "emitters", count: rows.length };
  return { ok: false, reason: "unknown" };
}

function csvCheck(text: string): FileCheck {
  const lines = text.trim().split(/\r?\n/).filter((line) => line.trim() && !line.trim().startsWith("#"));
  const header = lines[0]?.toLowerCase() ?? "";
  if (header.includes("name") && header.includes("mhz")) {
    return lines.length > 1 ? { ok: true, role: "emitters", count: lines.length - 1 } : { ok: false, reason: "empty" };
  }
  return { ok: false, reason: "unknown" };
}

/** What a file is, from its text. */
export function inspectFile(text: string): FileCheck {
  if (!text.trim()) return { ok: false, reason: "empty" };
  // Anything that does not start like JSON is read as CSV.
  if (!/^[[{]/.test(text.trimStart())) return csvCheck(text);

  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch (error) {
    return { ok: false, reason: "invalid", message: error instanceof Error ? error.message : undefined };
  }

  if (Array.isArray(value)) return rowsCheck(value);
  if (isObject(value) && Array.isArray(value.emitters)) return rowsCheck(value.emitters);
  return { ok: false, reason: "unknown" };
}

/** A file added in the app, once read and checked. */
export type AddedFile = { id: string; name: string; text: string | null; check: FileCheck | null };

export type Upload = { name: string; text: string };

/** The usable known-emitter lists, as POST /live/start and /live/role take them. */
export function knownEmitters(files: readonly AddedFile[]): Upload[] {
  return files.flatMap((file) => (file.text !== null && file.check?.ok ? [{ name: file.name, text: file.text }] : []));
}

/** Read and check a file in the browser; too-large files are refused before reading. */
export async function readFile(file: File): Promise<{ text: string | null; check: FileCheck }> {
  if (file.size > MAX_FILE_BYTES) return { text: null, check: { ok: false, reason: "too_big" } };
  const text = await file.text();
  return { text, check: inspectFile(text) };
}
