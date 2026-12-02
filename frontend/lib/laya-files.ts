/**
 * Tells what a file added in the app is, from its contents: a recording (signal rows, or an
 * rtl_power / hackrf_sweep CSV), a Laya questions file, or a list of the site's known
 * emitters. This only labels the file; the Laya service does the real checks on a scan
 * (pipeline/inputs.py, pipeline/uploads.py). Pure, tested in laya-files.test.ts.
 */

export type FileRole = "data" | "knowledge" | "emitters";
/** Kept for the error a scan can name: which kind of file was wrong. */
export type LayaRole = FileRole;

export type FileCheck =
  | { ok: true; role: FileRole; count: number; sweep?: boolean }
  | { ok: false; reason: "empty" | "invalid" | "unknown" | "too_big"; message?: string };

// The proxy caps a request at 5 MB once the files are wrapped in JSON.
export const MAX_FILE_BYTES = 2 * 1024 * 1024;

const isObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const EMITTER_KEYS = ["low_mhz", "high_mhz", "frequency_mhz"];
const isEmitter = (value: unknown) =>
  isObject(value) && "name" in value && !("center_frequency_hz" in value) && EMITTER_KEYS.some((key) => key in value);

function rowsCheck(rows: unknown[]): FileCheck {
  if (rows.length === 0 || !rows.every(isObject)) return { ok: false, reason: "unknown" };
  if (rows.every(isEmitter)) return { ok: true, role: "emitters", count: rows.length };
  return { ok: true, role: "data", count: rows.length };
}

// One JSON object per line, as in data/observations-full.jsonl.
function parseLines(text: string): unknown[] | null {
  const rows: unknown[] = [];
  for (const line of text.split("\n")) {
    if (!line.trim()) continue;
    try {
      rows.push(JSON.parse(line));
    } catch {
      return null;
    }
  }
  return rows.length > 0 && isObject(rows[0]) ? rows : null;
}

function csvCheck(text: string): FileCheck {
  const lines = text.trim().split(/\r?\n/).filter((line) => line.trim() && !line.trim().startsWith("#"));
  const header = lines[0]?.toLowerCase() ?? "";
  if (header.includes("name") && header.includes("mhz")) {
    return lines.length > 1 ? { ok: true, role: "emitters", count: lines.length - 1 } : { ok: false, reason: "empty" };
  }
  // rtl_power / hackrf_sweep: date, time, low Hz, high Hz, step, samples, then dB values.
  const sweep = lines.filter((line) => line.split(",").length >= 7);
  if (sweep.length > 0) return { ok: true, role: "data", count: sweep.length, sweep: true };
  return { ok: false, reason: "unknown" };
}

/** What a file is, from its name and text. */
export function inspectFile(text: string): FileCheck {
  if (!text.trim()) return { ok: false, reason: "empty" };
  // Anything that does not start like JSON is read as CSV (a sweep or an emitter list).
  if (!/^[[{]/.test(text.trimStart())) return csvCheck(text);

  let value: unknown;
  try {
    value = JSON.parse(text);
  } catch (error) {
    const rows = parseLines(text);
    if (rows) return rowsCheck(rows);
    return { ok: false, reason: "invalid", message: error instanceof Error ? error.message : undefined };
  }

  if (Array.isArray(value)) return rowsCheck(value);
  if (isObject(value)) {
    if (Array.isArray(value.emitters)) {
      const check = rowsCheck(value.emitters);
      return check.ok ? { ok: true, role: "emitters", count: value.emitters.length } : check;
    }
    if ("center_frequency_hz" in value) return rowsCheck([value]);
    const questions = Object.values(value);
    if (questions.length > 0 && questions.every((item) => isObject(item) && isObject(item.criteria))) {
      return { ok: true, role: "knowledge", count: questions.length };
    }
  }
  return { ok: false, reason: "unknown" };
}

/** A file added in the app, once read and checked. */
export type AddedFile = { id: string; name: string; text: string | null; check: FileCheck | null };

export type Upload = { name: string; text: string };
export type ScanFiles = { data: Upload[]; knowledge: Upload[]; emitters: Upload[] };

/** The usable added files, by what they are, as a scan sends them (POST /scan and /scene). */
export function filesForScan(files: readonly AddedFile[]): ScanFiles {
  const found: ScanFiles = { data: [], knowledge: [], emitters: [] };
  for (const file of files) {
    if (file.text !== null && file.check?.ok) found[file.check.role].push({ name: file.name, text: file.text });
  }
  return found;
}

/** What a scan plays: the demo scene (plus any added files), or only the added recordings. */
export type ScanSource = "scene" | "recording";

/** The body of POST /scan and /scene: the scene's name (none for a recording) and the added files. */
export function scanInputs(source: ScanSource, scene: string, files: readonly AddedFile[]) {
  return { scene: source === "scene" ? scene : null, ...filesForScan(files) };
}

/** Read and check a file in the browser; too-large files are refused before reading. */
export async function readFile(file: File): Promise<{ text: string | null; check: FileCheck }> {
  if (file.size > MAX_FILE_BYTES) return { text: null, check: { ok: false, reason: "too_big" } };
  const text = await file.text();
  return { text, check: inspectFile(text) };
}
