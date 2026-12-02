"""One pass over a list of frequencies: record each, find its bursts, classify them.

`scan` is what the app will call; `ui.live_cli` only displays its results. Two
classifiers can name the bursts:

- `RadioHoundClassifier` (the default): trained on the team's own HackRF recordings
  (`pipeline.signal_classifier`, model in `models/signal-classifier/`).
- `RoutedClassifier`: the mod-classifier wave 5 models through `service.classify`,
  the Burst Router's own path (needs the `.venv-ui` environment).

Without a classifier, the bursts are found and measured but not classified (to
test the radio on its own).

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
    Stop("Cellular (AWS)", 2130e6),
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


class RadioHoundClassifier:
    """The signal classifier trained on the RadioHound HackRF recordings (`pipeline.signal_classifier`).

    Its `classify` removes the DC offset and skips the DC spike itself, measures each
    signal (`pipeline.signal_features`) and names it with a demo class, or "unknown"
    below the calibrated threshold. Signals it calls noise are counted but not shown."""

    name = "radiohound"

    def __init__(self, path: Path | None = None):
        from pipeline import signal_classifier

        self._module = signal_classifier
        self.model = signal_classifier.load(path) if path else signal_classifier.load()

    def describe(self) -> str:
        return f"RadioHound classifier (\"unknown\" below {self.model.meta['threshold']:.0%} confidence)"

    def classify(self, rec: service.Recording) -> tuple[list[dict], int]:
        rows = self._module.classify(self.model, rec.iq, rec.sample_rate_hz, rec.center_frequency_hz,
                                     keep_noise=True)
        shown = [row for row in rows if row["label_guess"] != "noise"]
        for row in shown:
            row["class"] = row["label"]
            row["band"] = band_of(row["center_frequency_hz"])
            notes = [] if row["modulation"] == self._module.UNKNOWN else [row["modulation"]]
            if row["label"] == self._module.UNKNOWN:
                notes.append(f"guess: {row['label_guess']}")
            row["detail"] = ", ".join(notes)
        return shown, len(rows)


class RoutedClassifier:
    """The mod-classifier wave 5 models with band routing: the Burst Router's own `service.classify`."""

    name = "mod"

    def __init__(self, bank: service.Bank | None = None):
        self.bank = bank or service.load_bank()

    def describe(self) -> str:
        return "mod-classifier wave 5 (CNN, kNN, LightGBM, routed by band)"

    def classify(self, rec: service.Recording) -> tuple[list[dict], int]:
        result = service.classify(self.bank, rec)
        for row in result["bursts"]:
            row["detail"] = f"{row['chosen_label']}, {row['agreement']}"
            if row.get("always_on"):
                row["detail"] += ", always on"
        return result["bursts"], result["bursts_found"]


CLASSIFIERS = {"radiohound": RadioHoundClassifier, "mod": RoutedClassifier}


class Classifier(Protocol):
    name: str

    def describe(self) -> str: ...

    def classify(self, rec: service.Recording) -> tuple[list[dict], int]: ...


@dataclass
class StopResult:
    stop: Stop
    band: str
    spectrum_db: np.ndarray  # SPECTRUM_BINS levels in dB above the noise floor, low to high frequency
    peak_db: float
    bursts: list[dict]  # rows with class, confidence and detail, or detect_bursts dicts when not classified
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


def process(stop: Stop, rec: service.Recording, classifier: Classifier | None = None) -> StopResult:
    """Bursts (classified when a classifier is given) and spectrum for one recording."""
    started = time.monotonic()
    if classifier is not None:
        bursts, found = classifier.classify(rec)
    else:
        bursts = detect_bursts(rec.iq, rec.sample_rate_hz, rec.center_frequency_hz)
        found = len(bursts)
        for burst in bursts:
            burst["band"] = band_of(burst["center_frequency_hz"])
    levels = spectrum(rec.iq)
    return StopResult(stop, band_of(stop.frequency_hz), levels, float(levels.max()), bursts, found,
                      classifier is not None, time.monotonic() - started, rec)


def scan(stops: list[Stop], source: Source, classifier: Classifier | None = None,
         on_result: Callable[[StopResult], None] | None = None) -> list[StopResult]:
    """Record and process each stop in order. `on_result` is called after each one (for a live display)."""
    results = []
    for stop in stops:
        started = time.monotonic()
        rec = source.read(stop.frequency_hz)
        result = process(stop, rec, classifier)
        result.seconds = time.monotonic() - started
        results.append(result)
        if on_result is not None:
            on_result(result)
    return results
