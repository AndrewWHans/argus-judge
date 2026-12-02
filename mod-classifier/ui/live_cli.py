"""Watch what the HackRF hears, in the terminal. For testing the radio and the live path before the app uses it.

    cd mod-classifier
    ../.venv/bin/python -m ui.live_cli --no-classify --once     # radio only: one pass, then exit
    ../.venv/bin/python -m ui.live_cli                           # live screen, RadioHound classifier
    ../.venv/bin/python -m ui.live_cli --freq 2.437G --save captures/
    ../.venv/bin/python -m ui.live_cli --replay captures/         # play saved recordings, no radio
    .venv-ui/bin/python -m ui.live_cli --classifier mod          # the mod-classifier wave 5 models instead

Everything shown comes from `ui.live.scan`, the function the app will call. Receive only.
"""

from __future__ import annotations

import argparse
import json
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
# Width of every stops-table column except the spectrum, borders included.
OTHER_COLUMNS = 84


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


def stops_table(stops: list[live.Stop], results: dict[live.Stop, live.StopResult], width: int = 140) -> Table:
    columns = max(16, width - OTHER_COLUMNS)
    table = Table(expand=True, title="What each frequency looks like (20 MHz wide, centre in the middle)")
    for name, justify in (("Stop", "left"), ("Centre", "right"), ("Band", "left"), ("Spectrum (dB above floor)", "left"),
                          ("Peak", "right"), ("Bursts", "right")):
        table.add_column(name, justify=justify, no_wrap=True)
    for stop in stops:
        result = results.get(stop)
        if result is None:
            table.add_row(stop.name, megahertz(stop.frequency_hz), "", Text("waiting...", style="dim"), "", "")
            continue
        colour = "green" if result.peak_db >= 20 else "yellow" if result.peak_db >= 10 else "dim"
        table.add_row(stop.name, megahertz(stop.frequency_hz), result.band,
                      Text(sparkline(result.spectrum_db, columns), style=colour), f"{result.peak_db:.0f} dB",
                      str(result.bursts_found))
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
    for burst in rows[:MAX_BURST_ROWS]:
        cells = [megahertz(burst["center_frequency_hz"]), bandwidth(burst["bandwidth_hz"]), f"{burst['snr_db']:.1f} dB",
                 duration(burst), burst.get("band", "")]
        if classified:
            label = burst.get("class", "")
            cells += [Text(label, style="yellow" if label == "unknown" else "bold"),
                      f"{burst.get('confidence', 0):.0%}", Text(burst.get("detail", ""), style="dim")]
        table.add_row(*cells)
    if not rows:
        table.add_row(Text("No burst rose above the noise floor.", style="dim"))
    return table


def screen(header: str, stops, results, width: int = 140) -> Group:
    return Group(Panel(header, title="Argus live (receive only)"), stops_table(stops, results, width),
                 bursts_table(results))


def json_rows(result: live.StopResult, when: str) -> list[dict]:
    """Bursts as plain JSON rows (no probability arrays)."""
    out = []
    for burst in result.bursts:
        row = {key: value for key, value in burst.items() if key != "models"}
        row.update({"time": when, "stop": result.stop.name, "tuned_hz": result.stop.frequency_hz})
        out.append(row)
    return out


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
    p.add_argument("--save", type=Path, help="also save every recording here as SigMF (replay or upload to the Burst Router)")
    p.add_argument("--replay", type=Path, help="play recordings saved with --save instead of using the radio")
    p.add_argument("--json", type=Path, help="append every burst to this JSONL file")
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    console = Console()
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
    except hackrf.HackRFError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1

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

    results: dict[live.Stop, live.StopResult] = {}
    passes, last_pass_s = 0, None

    def header() -> str:
        timing = f", last pass {last_pass_s:.1f} s" if last_pass_s else ""
        mode = classifier.describe() if classifier else "bursts only (no classifier)"
        return f"{radio}\nPass {passes + 1}{timing} · {mode} · Ctrl+C to stop"

    def record(result: live.StopResult, display: Live | None) -> None:
        results[result.stop] = result
        when = datetime.now(timezone.utc).isoformat()
        if args.save and not args.replay and result.recording is not None:
            hackrf.save_sigmf(result.recording, args.save, lna_db=args.lna, vga_db=args.vga, amp=args.amp)
        result.recording = None  # about 16 MB per stop; the display does not need it
        if args.json:
            with args.json.open("a") as out:
                for row in json_rows(result, when):
                    out.write(json.dumps(row, default=float) + "\n")
        if display is not None:
            display.update(screen(header(), stops, results, console.width))

    try:
        if args.once:
            with console.status("Recording..."):
                live.scan(stops, source, classifier, on_result=lambda r: record(r, None))
            console.print(screen(header(), stops, results, console.width))
            return 0
        with Live(screen(header(), stops, results, console.width), console=console, refresh_per_second=4) as display:
            while True:
                started = time.monotonic()
                live.scan(stops, source, classifier, on_result=lambda r: record(r, display))
                passes, last_pass_s = passes + 1, time.monotonic() - started
                display.update(screen(header(), stops, results, console.width))
    except hackrf.HackRFError as exc:
        console.print(f"[red]{exc}[/red]")
        return 1
    except KeyboardInterrupt:
        console.print("Stopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
