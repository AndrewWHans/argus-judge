"""One pass over a list of frequencies: record each, find its bursts, classify them.

`scan` is what the app will call; `ui.live_cli` only displays its results. Each
stop goes through `service.classify`, the Burst Router's own path (detect_bursts,
the training front end, every model, band routing), so a live burst is treated
exactly like a burst in an uploaded file. Without a model bank, the bursts are
found and measured but not classified (to test the radio on its own).

A source is anything with `read(frequency_hz) -> service.Recording`: the HackRF
(`HackRFSource`) or a folder of saved recordings (`ReplaySource`).
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

import numpy as np

from ui import hackrf, service  # first: service puts the repo root (for pipeline/) on sys.path

from mcls.contracts import band_of  # noqa: E402
from pipeline.features import detect_bursts  # noqa: E402


@dataclass(frozen=True)
class Stop:
    name: str
    frequency_hz: float


# Everyday signals the classifier's bands cover. FM is there to check the antenna:
# broadcast stations are always on and strong.
PRESETS = (
    Stop("FM radio", 98.0e6),
    Stop("433 MHz sensors", 433.92e6),
    Stop("915 MHz ISM", 915.0e6),
    Stop("Wi-Fi ch 1", 2412e6),
    Stop("Wi-Fi ch 6", 2437e6),
    Stop("Wi-Fi ch 11", 2462e6),
    Stop("5.8 GHz", 5785e6),
)

SPECTRUM_BINS = 64
FFT_SIZE = 1024


class Source(Protocol):
    def read(self, frequency_hz: float) -> service.Recording: ...


@dataclass
class HackRFSource:
    """The HackRF plugged into this computer."""

    lna_db: int = hackrf.LNA_DB
    vga_db: int = hackrf.VGA_DB
    amp: bool = False
    seconds: float = hackrf.SECONDS
    runner: hackrf.Runner = hackrf.run

    def read(self, frequency_hz: float) -> service.Recording:
        return hackrf.capture(frequency_hz, seconds=self.seconds, lna_db=self.lna_db, vga_db=self.vga_db,
                              amp=self.amp, runner=self.runner)


@dataclass
class ReplaySource:
    """Recordings saved with `--save`, played back in turn for each frequency."""

    folder: Path
    files: dict[float, list[Path]] = field(default_factory=dict)
    _next: dict[float, int] = field(default_factory=lambda: defaultdict(int))

    def __post_init__(self):
        self.folder = Path(self.folder)
        found = defaultdict(list)
        for meta in sorted(self.folder.glob("*.sigmf-meta")):
            captures = json.loads(meta.read_text()).get("captures") or [{}]
            if captures[0].get("core:frequency") is not None:
                found[float(captures[0]["core:frequency"])].append(meta)
        if not found:
            raise hackrf.HackRFError(f"No saved recordings (.sigmf-meta) in {self.folder}.")
        self.files = dict(found)

    def stops(self) -> list[Stop]:
        return [Stop("saved", f) for f in sorted(self.files)]

    def read(self, frequency_hz: float) -> service.Recording:
        paths = self.files.get(frequency_hz)
        if not paths:
            raise hackrf.HackRFError(f"No saved recording at {frequency_hz / 1e6:.3f} MHz in {self.folder}.")
        index = self._next[frequency_hz]
        self._next[frequency_hz] = index + 1
        return hackrf.load_sigmf(paths[index % len(paths)])


@dataclass
class StopResult:
    stop: Stop
    band: str
    spectrum_db: np.ndarray  # SPECTRUM_BINS levels in dB above the noise floor, low to high frequency
    peak_db: float
    bursts: list[dict]  # service.classify rows, or detect_bursts dicts when not classified
    bursts_found: int
    classified: bool
    seconds: float  # wall time for recording + processing
    recording: service.Recording | None = None


def spectrum(iq: np.ndarray, bins: int = SPECTRUM_BINS) -> np.ndarray:
    """Average power spectrum in `bins` columns (each the strongest of its FFT bins), in dB above the median."""
    usable = len(iq) - len(iq) % FFT_SIZE
    if usable == 0:
        return np.zeros(bins)
    frames = iq[:usable].reshape(-1, FFT_SIZE) * np.hanning(FFT_SIZE).astype(np.float32)
    power = np.fft.fftshift((np.abs(np.fft.fft(frames, axis=1)) ** 2).mean(axis=0))
    columns = power[: FFT_SIZE - FFT_SIZE % bins].reshape(bins, -1).max(axis=1)
    floor = max(float(np.median(power)), 1e-30)
    return 10 * np.log10(np.maximum(columns, 1e-30) / floor)


def process(stop: Stop, rec: service.Recording, bank: service.Bank | None = None) -> StopResult:
    """Bursts (classified when a bank is given) and spectrum for one recording."""
    started = time.monotonic()
    if bank is not None:
        result = service.classify(bank, rec)
        bursts, found = result["bursts"], result["bursts_found"]
    else:
        bursts = detect_bursts(rec.iq, rec.sample_rate_hz, rec.center_frequency_hz)
        found = len(bursts)
        for burst in bursts:
            burst["band"] = band_of(burst["center_frequency_hz"])
    levels = spectrum(rec.iq)
    return StopResult(stop, band_of(stop.frequency_hz), levels, float(levels.max()), bursts, found,
                      bank is not None, time.monotonic() - started, rec)


def scan(stops: list[Stop], source: Source, bank: service.Bank | None = None,
         on_result: Callable[[StopResult], None] | None = None) -> list[StopResult]:
    """Record and process each stop in order. `on_result` is called after each one (for a live display)."""
    results = []
    for stop in stops:
        started = time.monotonic()
        rec = source.read(stop.frequency_hz)
        result = process(stop, rec, bank)
        result.seconds = time.monotonic() - started
        results.append(result)
        if on_result is not None:
            on_result(result)
    return results
