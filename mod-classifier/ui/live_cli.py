"""Watch what the HackRF hears, in the terminal. For testing the radio and the live path before the app uses it.

    cd mod-classifier
    ../.venv/bin/python -m ui.live_cli --no-classify --once     # radio only: one pass, then exit
    ../.venv/bin/python -m ui.live_cli                           # live screen, RadioHound classifier
    ../.venv/bin/python -m ui.live_cli --freq 2.437G --save captures/
    ../.venv/bin/python -m ui.live_cli --replay captures/         # play saved recordings, no radio
    ../.venv/bin/python -m ui.live_cli --find-spurs captures/spurs.json   # once, antenna unplugged
    ../.venv/bin/python -m ui.live_cli --save captures/day1 --save-every 2 --label classroom   # all-day recording
    .venv-ui/bin/python -m ui.live_cli --classifier mod          # the mod-classifier wave 5 models instead

Everything shown comes from `ui.live.scan`, the function the app will call. Receive only.
"""

from __future__ import annotations

import argparse
import json
import shutil
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from ui import hackrf, live

from pipeline.ingest import hertz  # noqa: E402  (service put the repo root on sys.path)

BLOCKS = " ▁▂▃▄▅▆▇█"
# dB above the noise floor that fills a column of the sparkline.
FULL_SCALE_DB = 40.0
# Below this many dB above the floor a column stays blank (noise wobble).
BLANK_BELOW_DB = 3.0
MAX_BURST_ROWS = 15
# Width of every stops-table column except the spectrum and Seen, borders included.
OTHER_COLUMNS = 84
SEEN_WIDTH = 30
# Recording: seconds kept per saved stop (about a RadioHound recording), and the free space kept.
SAVE_SECONDS = 0.03
MIN_FREE_BYTES = 5e9
DEFAULT_SPURS = Path("captures/spurs.json")
SPUR_PASSES = 5


def sparkline(levels_db: np.ndarray, width: int | None = None, full_scale_db: float = FULL_SCALE_DB) -> str:
    """One character per column: blank near the noise floor, full block at `full_scale_db` or more.

    With `width` under the number of levels, neighbouring levels are merged (strongest kept)."""
    levels = np.asarray(levels_db, dtype=float)
    if width is not None and 0 < width < len(levels):
        edges = np.linspace(0, len(levels), width + 1).round().astype(int)
        levels = np.array([levels[a:b].max() for a, b in zip(edges[:-1], edges[1:])])
    steps = len(BLOCKS) - 1
    index = np.clip(np.ceil(levels / full_scale_db * steps), 0, steps).astype(int)
    index[levels < BLANK_BELOW_DB] = 0
    return "".join(BLOCKS[i] for i in index)


def megahertz(hz: float) -> str:
    return f"{hz / 1e6:,.3f} MHz"


def bandwidth(hz: float) -> str:
    return f"{hz / 1e6:.2f} MHz" if hz >= 1e6 else f"{hz / 1e3:.0f} kHz"


def duration(burst: dict) -> str:
    if burst.get("end_s") is None:
        return "runs on"
    seconds = burst["end_s"] - burst["start_s"]
    return f"{seconds * 1e3:.2f} ms" if seconds >= 1e-3 else f"{seconds * 1e6:.0f} µs"


def seen_text(seen: list[live.Seen], limit: int = 2) -> Text:
    if not seen:
        return Text("-", style="dim")
    text = Text()
    for index, item in enumerate(seen[:limit]):
        if index:
            text.append(" · ", style="dim")
        steady = item.passes * 2 > item.of
        text.append(item.name, style="bold green" if steady else "")
        text.append(f" {item.passes}/{item.of}", style="dim")
    return text


def stops_table(stops: list[live.Stop], results: dict[live.Stop, live.StopResult], history: live.History | None = None,
                width: int = 160) -> Table:
    columns = max(16, width - OTHER_COLUMNS - (SEEN_WIDTH if history else 0))
    table = Table(expand=True, title="What each frequency looks like (20 MHz wide, centre in the middle)")
    headers = [("Stop", "left"), ("Centre", "right"), ("Band", "left"), ("Spectrum (dB above floor)", "left"),
               ("Peak", "right"), ("Bursts", "right")]
    if history:
        headers.append((f"Seen (last {history.passes} passes)", "left"))
    for name, justify in headers:
        table.add_column(name, justify=justify, no_wrap=True)
    for stop in stops:
        result = results.get(stop)
        if result is None:
            cells = [stop.name, megahertz(stop.frequency_hz), "", Text("waiting...", style="dim"), "", ""]
        else:
            colour = "green" if result.peak_db >= 20 else "yellow" if result.peak_db >= 10 else "dim"
            count = Text(str(len(result.bursts)))
            if result.hidden:
                count.append(f" +{result.hidden} hidden", style="dim")
            cells = [stop.name, megahertz(stop.frequency_hz), result.band,
                     Text(sparkline(result.spectrum_db, columns), style=colour), f"{result.peak_db:.0f} dB", count]
        if history:
            cells.append(seen_text(history.seen(stop)))
        table.add_row(*cells)
    return table


def bursts_table(results: dict[live.Stop, live.StopResult]) -> Table:
    rows = [b for r in results.values() for b in r.bursts]
    rows.sort(key=lambda b: b.get("snr_db", 0), reverse=True)
    classified = any(r.classified for r in results.values())
    table = Table(expand=True, title=f"Strongest bursts from the latest pass ({len(rows)} in all)")
    for name in ("Frequency", "Width", "SNR", "Length", "Band"):
        table.add_column(name, justify="right" if name in ("Width", "SNR", "Length") else "left")
    if classified:
        for name in ("Class", "Conf.", "Detail"):
            table.add_column(name, justify="right" if name == "Conf." else "left")
    table.add_column("Rule says (reference, not the model)")
    for burst in rows[:MAX_BURST_ROWS]:
        cells = [megahertz(burst["center_frequency_hz"]), bandwidth(burst["bandwidth_hz"]), f"{burst['snr_db']:.1f} dB",
                 duration(burst), burst.get("band", "")]
        if classified:
            label = burst.get("class", "")
            cells += [Text(label, style="yellow" if label == "unknown" else "bold"),
                      f"{burst.get('confidence', 0):.0%}", Text(burst.get("detail", ""), style="dim")]
        cells.append(Text(burst.get("rule_class", ""), style="cyan"))
        table.add_row(*cells)
    if not rows:
        table.add_row(Text("No burst rose above the noise floor.", style="dim"))
    return table


def screen(header: str, stops, results, history: live.History | None = None, width: int = 160) -> Group:
    return Group(Panel(header, title="Argus live (receive only)"), stops_table(stops, results, history, width),
                 bursts_table(results))


def json_rows(result: live.StopResult, when: str, label: str | None = None) -> list[dict]:
    """Bursts as plain JSON rows (no probability arrays)."""
    out = []
    for burst in result.bursts:
        row = {key: value for key, value in burst.items() if key != "models"}
        row.update({"time": when, "stop": result.stop.name, "tuned_hz": result.stop.frequency_hz})
        if label:
            row["session_label"] = label
        out.append(row)
    return out


class Saver:
    """Saves recordings on every Nth pass, and stops before the disk fills."""

    def __init__(self, folder: Path, *, every: int = 1, seconds: float | None = SAVE_SECONDS, label: str | None = None,
                 min_free_bytes: float = MIN_FREE_BYTES, settings: dict | None = None):
        self.folder, self.every, self.seconds, self.label = Path(folder), max(1, every), seconds, label
        self.min_free_bytes, self.settings = min_free_bytes, settings or {}
        self.session = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.saved, self.bytes, self.started, self.stopped = 0, 0, time.monotonic(), False

    def free_bytes(self) -> int:
        return shutil.disk_usage(self.folder).free

    def maybe_save(self, rec, pass_index: int) -> bool:
        if self.stopped or pass_index % self.every:
            return False
        if self.free_bytes() < self.min_free_bytes:
            self.stopped = True
            return False
        meta = hackrf.save_sigmf(rec, self.folder, seconds=self.seconds, label=self.label, session=self.session,
                                 **self.settings)
        data = meta.with_name(meta.name.replace(".sigmf-meta", ".sigmf-data"))
        self.saved += 1
        self.bytes += data.stat().st_size + meta.stat().st_size
        return True

    def status(self) -> str:
        if self.stopped:
            return f"[red]saving STOPPED: under {self.min_free_bytes / 1e9:.0f} GB free[/red] ({self.saved} saved)"
        hours = max(time.monotonic() - self.started, 1.0) / 3600
        return (f"saving to {self.folder} every {self.every} pass(es): {self.saved} files, {self.bytes / 1e6:,.0f} MB, "
                f"~{self.bytes / 1e6 / hours:,.0f} MB/h, {self.free_bytes() / 1e9:.0f} GB free")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Show live HackRF recordings and the bursts in them. Receive only.")
    p.add_argument("--freq", type=hertz, action="append", help="centre frequency, e.g. 2.437G (repeat for more; "
                   "default: the preset list)")
    p.add_argument("--lna", type=int, default=hackrf.LNA_DB, help="LNA gain, 0-40 in steps of 8 (default %(default)s)")
    p.add_argument("--vga", type=int, default=hackrf.VGA_DB, help="VGA gain, 0-62 in steps of 2 (default %(default)s)")
    p.add_argument("--amp", action="store_true", help="turn on the RF amplifier (+11 dB); off by default, can "
                   "overload near strong transmitters")
    p.add_argument("--seconds", type=float, default=hackrf.SECONDS, help="seconds recorded per frequency "
                   "(default %(default)s)")
    p.add_argument("--classifier", choices=sorted(live.CLASSIFIERS), default="radiohound",
                   help="radiohound: trained on our HackRF recordings (default); mod: mod-classifier wave 5 "
                   "(needs .venv-ui)")
    p.add_argument("--no-classify", action="store_true", help="find bursts only; no models (radio test)")
    p.add_argument("--once", action="store_true", help="one pass, print it and exit")
    p.add_argument("--history", type=int, default=5, help="passes remembered for the Seen column (default %(default)s)")
    p.add_argument("--min-snr", type=float, default=live.MIN_SNR_DB, help="hide bursts weaker than this, in dB "
                   "(default %(default)s)")
    p.add_argument("--spurs", type=Path, help=f"hide the radio's own spurs listed in this file (default: {DEFAULT_SPURS} "
                   "if it exists)")
    p.add_argument("--find-spurs", type=Path, metavar="FILE", help="with the antenna UNPLUGGED: record a few passes "
                   "and write the radio's own spurs to FILE, then exit")
    p.add_argument("--save", type=Path, help="also save recordings here as SigMF (replay, upload, or training data)")
    p.add_argument("--save-every", type=int, default=1, help="save only every Nth pass (default %(default)s)")
    p.add_argument("--save-seconds", type=float, default=SAVE_SECONDS, help="seconds kept per saved recording "
                   "(default %(default)s; 0 keeps the whole recording)")
    p.add_argument("--label", help="what is on the air, if you know (e.g. bluetooth-only, classroom); written into "
                   "saved files and JSON rows")
    p.add_argument("--replay", type=Path, help="play recordings saved with --save instead of using the radio")
    p.add_argument("--json", type=Path, help="append every shown burst to this JSONL file")
    return p


def find_spurs(stops, source, path: Path, console: Console, passes: int = SPUR_PASSES) -> int:
    if sys.stdin.isatty():
        console.input("[bold]Unplug the antenna[/bold] (the radio stays connected), then press Enter... ")
    results = []
    with console.status("Listening with no antenna..."):
        for _ in range(passes):
            results.append(live.scan(stops, source, None))
    spurs = live.find_spurs(results)
    spurs.save(path)
    console.print(f"{len(spurs.spurs)} spurs written to {path}:")
    for spur in spurs.spurs:
        console.print(f"  {megahertz(spur['frequency_hz'])}  ({bandwidth(spur['bandwidth_hz'])} wide)")
    console.print("Plug the antenna back in. The live screen hides these from now on.")
    return 0


def _stop_on_term(signum, frame):
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    console = Console()
    # `kill` or scripts/record.sh stopping it: end cleanly, like Ctrl+C.
    signal.signal(signal.SIGTERM, _stop_on_term)
    try:
        if args.replay:
            source = live.ReplaySource(args.replay)
            stops = [live.Stop(megahertz(f), f) for f in args.freq] if args.freq else source.stops()
            radio = f"replaying {args.replay}"
        else:
            stops = [live.Stop(megahertz(f), f) for f in args.freq] if args.freq else list(live.PRESETS)
            for stop in stops:
                hackrf.check_settings(stop.frequency_hz, args.lna, args.vga, args.seconds)
            board = hackrf.check()
            source = live.HackRFSource(args.lna, args.vga, args.amp, args.seconds)
            radio = (f"HackRF {board.serial[-8:]} (firmware {board.firmware}), LNA {args.lna} dB, VGA {args.vga} dB, "
                     f"amp {'ON' if args.amp else 'off'}, {args.seconds:g} s per stop")
        if args.find_spurs:
            return find_spurs(stops, source, args.find_spurs, console)
    except hackrf.HackRFError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1

    spurs_path = args.spurs or (DEFAULT_SPURS if DEFAULT_SPURS.is_file() else None)
    spurs = live.Spurs.load(spurs_path) if spurs_path else None

    classifier = None
    if not args.no_classify:
        try:
            with console.status("Loading the classifier..."):
                classifier = live.CLASSIFIERS[args.classifier]()
        except ImportError as exc:
            hint = ("mod-classifier/.venv-ui/bin/python (see ui/README.md)" if args.classifier == "mod"
                    else "the repo's .venv (pip install -r requirements.txt)")
            console.print(f"[red]The {args.classifier} classifier needs {exc.name}, which is missing.[/red] "
                          f"Run with {hint}, or add --no-classify.")
            return 1
        except (FileNotFoundError, ValueError) as exc:
            console.print(f"[red]{exc}[/red]")
            return 1

    saver = None
    if args.save and not args.replay:
        saver = Saver(args.save, every=args.save_every, seconds=args.save_seconds or None, label=args.label,
                      settings={"lna_db": args.lna, "vga_db": args.vga, "amp": args.amp})

    results: dict[live.Stop, live.StopResult] = {}
    history = live.History(args.history)
    passes, last_pass_s = 0, None

    def header() -> str:
        timing = f", last pass {last_pass_s:.1f} s" if last_pass_s else ""
        mode = classifier.describe() if classifier else "bursts only (no classifier)"
        hiding = f"hiding bursts under {args.min_snr:g} dB" + (f" and {len(spurs.spurs)} spurs" if spurs else
                                                                ", no spur list (see --find-spurs)")
        lines = [radio, f"Pass {passes + 1}{timing} · {mode} · {hiding} · Ctrl+C to stop"]
        if saver:
            lines.append(saver.status() + (f" · label: {args.label}" if args.label else ""))
        return "\n".join(lines)

    def record(result: live.StopResult, display: Live | None) -> None:
        live.tidy(result, args.min_snr, spurs)
        results[result.stop] = result
        history.add(result)
        when = datetime.now(timezone.utc).isoformat()
        if saver and result.recording is not None:
            saver.maybe_save(result.recording, passes)
        result.recording = None  # about 16 MB per stop; the display does not need it
        if args.json:
            with args.json.open("a") as out:
                for row in json_rows(result, when, args.label):
                    out.write(json.dumps(row, default=float) + "\n")
        if display is not None:
            display.update(screen(header(), stops, results, history, console.width))

    try:
        if args.once:
            with console.status("Recording..."):
                live.scan(stops, source, classifier, on_result=lambda r: record(r, None))
            console.print(screen(header(), stops, results, history, console.width))
            return 0
        with Live(screen(header(), stops, results, history, console.width), console=console,
                  refresh_per_second=4) as display:
            while True:
                started = time.monotonic()
                live.scan(stops, source, classifier, on_result=lambda r: record(r, display))
                passes, last_pass_s = passes + 1, time.monotonic() - started
                display.update(screen(header(), stops, results, history, console.width))
    except hackrf.HackRFError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1
    except KeyboardInterrupt:
        console.print("Stopped." + (f" {saver.status()}" if saver else ""))
        return 0


if __name__ == "__main__":
    sys.exit(main())
