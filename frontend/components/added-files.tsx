"use client";

import { useRef, useState, type DragEvent, type FC, type ReactNode } from "react";
import { FileIcon, LoaderIcon, UploadIcon, XIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { OpenPacketLink, PacketExport } from "@/components/packet";
import { useAnalysis, type AnalysisSummary } from "@/hooks/use-analysis";
import { useT, type MessageKey } from "@/lib/i18n";
import { filesForScan, type AddedFile, type FileCheck } from "@/lib/laya-files";
import { cn } from "@/lib/utils";

const BAD: Record<Extract<FileCheck, { ok: false }>["reason"], MessageKey> = {
  empty: "files.bad.empty",
  invalid: "files.bad.invalid",
  unknown: "files.bad.unknown",
  too_big: "files.bad.too_big",
};

function describe(file: AddedFile, t: (key: MessageKey, vars?: Record<string, string | number>) => string) {
  const check = file.check;
  if (!check) return { text: t("files.checking"), ok: true };
  if (!check.ok) return { text: t(BAD[check.reason]), ok: false };
  const key: MessageKey = check.role === "data" ? (check.sweep ? "files.sweep" : "files.data") : `files.${check.role}`;
  return { text: t(key, { n: check.count }), ok: true };
}

/** Choose or drop files, and the list of files added so far. They stay until removed. */
const FilePicker: FC = () => {
  const { t } = useT();
  const files = useAnalysis((s) => s.files);
  const addFiles = useAnalysis((s) => s.addFiles);
  const removeFile = useAnalysis((s) => s.removeFile);
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);

  const onDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setOver(false);
    addFiles(event.dataTransfer.files);
  };

  return (
    <div className="flex flex-col gap-3">
      <div
        onDragOver={(event) => {
          if (!event.dataTransfer.types.includes("Files")) return;
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
        className={cn(
          "flex flex-wrap items-center gap-3 rounded-xl border border-dashed px-4 py-4 text-sm transition-colors motion-reduce:transition-none",
          over ? "border-emerald-500/70 bg-emerald-500/10" : "border-foreground/20",
        )}
      >
        <Button type="button" variant="outline" size="sm" onClick={() => input.current?.click()}>
          <UploadIcon aria-hidden />
          {t("files.choose")}
        </Button>
        <span className="text-muted-foreground">{t("files.drop")}</span>
        <input
          ref={input}
          type="file"
          multiple
          accept=".json,.jsonl,.csv,application/json,text/csv"
          className="sr-only"
          tabIndex={-1}
          onChange={(event) => {
            if (event.target.files) addFiles(event.target.files);
            event.target.value = "";
          }}
        />
      </div>
      {files.length > 0 && (
        <ul className="flex flex-col gap-1.5">
          {files.map((file) => {
            const { text, ok } = describe(file, t);
            return (
              <li key={file.id} className="bg-muted/40 flex items-center gap-2 rounded-lg px-3 py-2 text-sm">
                {file.check ? (
                  <FileIcon aria-hidden className="text-muted-foreground size-4 shrink-0" />
                ) : (
                  <LoaderIcon aria-hidden className="text-muted-foreground size-4 shrink-0 animate-spin motion-reduce:animate-none" />
                )}
                <span className="min-w-0 truncate">{file.name}</span>
                <span className={cn("ms-auto shrink-0 text-xs", ok ? "text-muted-foreground" : "text-rose-400")}>{text}</span>
                <button
                  type="button"
                  onClick={() => removeFile(file.id)}
                  aria-label={t("files.remove", { name: file.name })}
                  className="text-muted-foreground hover:text-foreground shrink-0 rounded p-0.5"
                >
                  <XIcon aria-hidden className="size-4" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
};

const Panel: FC<{ id: string; title: string; intro: string; children: ReactNode }> = ({ id, title, intro, children }) => (
  <section id={id} aria-label={title} className="bg-muted/30 flex flex-col gap-3 rounded-2xl border p-4">
    <div>
      <h3 className="text-base font-medium">{title}</h3>
      <p className="text-muted-foreground mt-1 text-sm">{intro}</p>
    </div>
    {children}
  </section>
);

/** The scan error, when it was about one of the added files. */
const FileError: FC = () => {
  const error = useAnalysis((s) => s.error);
  if (!error?.field || !["data", "knowledge", "emitters"].includes(error.field)) return null;
  return (
    <p role="alert" className="text-sm text-rose-400">
      {error.message}
    </p>
  );
};

/** Scan page: scan a recording instead of the demo scene, or open a packet from the field. */
export const RecordingPanel: FC<{ id: string; onClose: () => void }> = ({ id, onClose }) => {
  const { t } = useT();
  const files = useAnalysis((s) => s.files);
  const scan = useAnalysis((s) => s.scan);
  const hasRecording = filesForScan(files).data.length > 0;
  return (
    <Panel id={id} title={t("rec.title")} intro={t("rec.intro")}>
      <FilePicker />
      <FileError />
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" disabled={!hasRecording} onClick={() => void scan("recording")}>
          {t("rec.scan")}
        </Button>
        <Button type="button" variant="ghost" onClick={onClose}>
          {t("rec.close")}
        </Button>
        {files.length > 0 && !hasRecording && <span className="text-muted-foreground text-xs">{t("files.needData")}</span>}
      </div>
      <p className="text-muted-foreground flex flex-wrap items-center gap-2 text-sm">
        {t("rec.packet")} <OpenPacketLink />
      </p>
    </Panel>
  );
};

/** Report page: add recordings or a list of known emitters, then scan again with them. */
export const AddDataPanel: FC<{ id: string }> = ({ id }) => {
  const { t } = useT();
  const files = useAnalysis((s) => s.files);
  const scan = useAnalysis((s) => s.scan);
  const usable = Object.values(filesForScan(files)).some((list) => list.length > 0);
  return (
    <Panel id={id} title={t("add.title")} intro={t("add.intro")}>
      <FilePicker />
      <FileError />
      <div>
        <Button type="button" disabled={!usable} onClick={() => void scan()}>
          {t("add.scan")}
        </Button>
      </div>
    </Panel>
  );
};

/** "Add data", next to Package for HQ: opens the panel in place. */
export const AddDataButton: FC<{ open: boolean; onToggle: () => void; controls: string }> = ({ open, onToggle, controls }) => {
  const { t } = useT();
  return (
    <Button type="button" variant="outline" size="sm" aria-expanded={open} aria-controls={controls} onClick={onToggle}>
      <UploadIcon aria-hidden />
      {t("add.button")}
    </Button>
  );
};

/** Which added files the current result includes, under the report. */
export const AddedNote: FC = () => {
  const { t } = useT();
  const added = useAnalysis((s) => s.summary?.added);
  const names = [...(added?.recordings ?? []), ...(added?.knowledge ?? []), ...(added?.emitters ?? [])];
  if (names.length === 0) return null;
  return <p className="text-muted-foreground text-xs">{t("add.files", { names: names.join(", ") })}</p>;
};

/** The report's last row: Package for HQ and Add data side by side, the panel opening in place. */
export const ReportActions: FC<{ summary: AnalysisSummary }> = ({ summary }) => {
  const [open, setOpen] = useState(false);
  return (
    <div className="flex flex-col gap-3">
      <AddedNote />
      <div className="flex flex-wrap items-start gap-3">
        <PacketExport summary={summary} />
        <AddDataButton open={open} onToggle={() => setOpen((value) => !value)} controls="add-data" />
      </div>
      {open && <AddDataPanel id="add-data" />}
    </div>
  );
};
