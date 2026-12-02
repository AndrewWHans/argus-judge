"""Files a user adds in the app: recordings to scan, and a site's list of known emitters.

A recording is a data file made by `python -m pipeline.ingest` (JSON or one object per
line), or an rtl_power / hackrf_sweep CSV, whose signals are found here the same way
ingest finds them. Raw IQ files are too large to upload; turn them into a data file first.

Known emitters are devices the site already knows about (its own radios, sensors, a
nearby station). A signal inside one of their frequency ranges is expected here
(lookup.check). The list is JSON, a list or {"emitters": [...]}, or a CSV with a header.
Each entry has a `name` and either `low_mhz` and `high_mhz`, or `frequency_mhz` with an
optional `width_khz` (default 200 kHz).
"""

import csv
import io
import json

from pipeline.inputs import InputError

DEFAULT_WIDTH_KHZ = 200.0


def _is_sweep(name, text):
    return name.lower().endswith(".csv") and not _looks_like_emitters_csv(text)


def _looks_like_emitters_csv(text):
    header = text.lstrip().split("\n", 1)[0].lower()
    return "name" in header and ("mhz" in header)


def recording_parts(uploads):
    """(name, text) per recording, ready for inputs.combine_observations. A sweep CSV becomes rows here."""
    parts = []
    for name, text in uploads:
        if _is_sweep(name, text):
            # Imported here so the service starts without numpy.
            from pipeline.sweep import SweepError, detect_signals, read_sweep

            try:
                rows = detect_signals(read_sweep(text))
            except SweepError as exc:
                raise InputError("data", f"{name}: {exc}") from exc
            if not rows:
                raise InputError("data", f"{name}: no signals stood out from the noise in this sweep.")
            for index, row in enumerate(rows):
                row["id"] = f"{name}#{index}"
                row["source"] = name
            parts.append((name, json.dumps(rows)))
        else:
            parts.append((name, text))
    return parts


def _number(entry, key, name):
    value = entry.get(key)
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise InputError("emitters", f"{name}: {key} must be a number, not {value!r}.") from exc


def _emitter(entry, name, index):
    if not isinstance(entry, dict):
        raise InputError("emitters", f"{name}: entry {index + 1} is not an object with a name and a frequency.")
    label = str(entry.get("name") or "").strip()
    if not label:
        raise InputError("emitters", f"{name}: entry {index + 1} has no name.")
    low, high = _number(entry, "low_mhz", name), _number(entry, "high_mhz", name)
    centre, width = _number(entry, "frequency_mhz", name), _number(entry, "width_khz", name)
    if low is None or high is None:
        if centre is None:
            raise InputError(
                "emitters", f"{name}: {label} needs low_mhz and high_mhz, or frequency_mhz (and width_khz)."
            )
        half = (width if width is not None else DEFAULT_WIDTH_KHZ) / 2000
        low, high = centre - half, centre + half
    if not 0 < low <= high:
        raise InputError("emitters", f"{name}: {label} has a frequency range that does not make sense.")
    return {"name": label, "low_hz": low * 1e6, "high_hz": high * 1e6, "source": name}


def parse_emitters(uploads):
    """Known emitters from every list given, as {name, low_hz, high_hz, source}."""
    found = []
    for name, text in uploads:
        is_json = text.lstrip().startswith(("[", "{"))
        if not is_json:
            entries = list(csv.DictReader(io.StringIO(text.lstrip())))
        else:
            try:
                value = json.loads(text)
            except json.JSONDecodeError as exc:
                raise InputError("emitters", f"{name} is not valid JSON: {exc.msg}.") from exc
            entries = value.get("emitters") if isinstance(value, dict) else value
            if not isinstance(entries, list):
                raise InputError("emitters", f"{name}: expected a list of emitters, or {{\"emitters\": [...]}}.")
        if not entries:
            raise InputError("emitters", f"{name} lists no emitters.")
        found += [_emitter(entry, name, index) for index, entry in enumerate(entries)]
    return found
