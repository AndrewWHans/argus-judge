"""Build data/context/model_reliability.json and radios.json for the classifier the demo uses.

The demo's classifier is Gabriel's room-trained model in models/signal-classifier/ (PR #17).
Every number here is read from his files, never typed in:

- models/signal-classifier/meta.json: classes, confidence threshold, what it was trained on.
- finetune/README.md, "Signal classifier (RadioHound)": the lab test table (clean and stress
  accuracy per class), the stress confusion matrix, and "Training on room recordings": the
  results at each place the model never trained on, and the lab scores after the retrain.
  `finetune/out/classifier_report.md` holds the full report but is not committed; when it is,
  point --report at it (same tables).

The previous model, Odon's wave-5 classifiers, is named from model_reliability_w5.json
(scripts/build_reliability.py).

    python scripts/build_classifier_reliability.py
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import reliability  # noqa: E402

META = ROOT / "models" / "signal-classifier" / "meta.json"
REPORT = ROOT / "finetune" / "README.md"
PREVIOUS = ROOT / "data" / "context" / "model_reliability_w5.json"
OUT = ROOT / "data" / "context"

# Words, not numbers: plain names, how the README names classes, and where the data came from.
NAMES = {
    "bluetooth": "Bluetooth",
    "carrier": "Steady tone (carrier)",
    "cellular": "Cellular (LTE)",
    "fm_broadcast": "FM radio",
    "keyfob_ook": "Key fob or sensor",
    "noise": "Noise",
    "psk": "Digital link (PSK)",
    "qam": "Digital link (QAM)",
    "wifi": "Wi-Fi",
}
PLACE_LABELS = {"BLE": "bluetooth", "FM": "fm_broadcast", "LTE": "cellular", "noise": "noise", "Wi-Fi": "wifi"}
RADIO = {"id": "hackrf_one", "name": "HackRF One", "sample_rate_hz": 20e6}
SOURCES = [
    {
        "id": "lab",
        "name": "RadioHound lab recordings",
        "what": "A signal generator played each class into a HackRF, one signal at a time, in a lab channel.",
        "real_or_simulated": "real",
        "recorded_by": "the team",
        "licence": "Team-recorded; ours to share",
        "open_licence": True,
    },
    {
        "id": "rooms",
        "name": "Room recordings",
        "what": "The HackRF listening in real places, labelled by Argus's reference rules (pipeline/signal_rules.py).",
        "real_or_simulated": "real",
        "recorded_by": "the team",
        "licence": "Team-recorded; ours to share",
        "open_licence": True,
        "note": "No cellular IQ is stored: phone-network recordings are measured, not kept.",
    },
]

# A class is well tested when it holds up under stress in the lab AND at every place it never trained on.
WELL_TESTED_ACCURACY = 0.85


def section(text, heading):
    """The text under a "### heading" (or "## heading"), up to the next heading of that level or higher."""
    match = re.search(rf"^(#+) {re.escape(heading)}\s*$", text, re.M)
    if not match:
        raise ValueError(f"No section {heading!r} in the report.")
    level = len(match.group(1))
    rest = text[match.end():]
    end = re.search(rf"^#{{1,{level}}} ", rest, re.M)
    return rest[: end.start()] if end else rest


def tables(text):
    """Every markdown table in the text, as lists of rows (each a list of cell strings)."""
    found, current = [], []
    for line in text.splitlines():
        if line.startswith("|"):
            cells = [cell.strip().strip("*").strip() for cell in line.strip().strip("|").split("|")]
            if not all(re.fullmatch(r"-+", cell) for cell in cells):
                current.append(cells)
        elif current:
            found.append(current)
            current = []
    if current:
        found.append(current)
    return found


def table_starting(text, first_header):
    for table in tables(text):
        if table[0][0].lower().startswith(first_header.lower()):
            return table
    raise ValueError(f"No table whose first column is {first_header!r}.")


def number(cell):
    """'1,231' -> 1231; '·' -> 0."""
    cell = cell.replace(",", "").strip()
    return 0 if cell in ("·", "") else int(cell)


def share(cell):
    """'98.4%' or '100%' -> 0.984."""
    match = re.match(r"([\d.]+)%", cell.strip())
    if not match:
        raise ValueError(f"Not a percentage: {cell!r}")
    return round(float(match.group(1)) / 100, 4)


def lab_results(report):
    """Per class: test windows and accuracy, clean and under stress (the 'Results' table)."""
    results = section(report, "Results")
    rows = table_starting(results, "class")
    lab = {}
    for row in rows[1:]:
        name = row[0]
        if name == "all":
            continue
        lab[name] = {
            "clean_windows": number(row[1]),
            "clean_accuracy": share(row[2]),
            "stress_windows": number(row[3]),
            "stress_accuracy": share(row[4]),
        }
    matrix = table_starting(results, "true")
    labels = matrix[0][1:]
    confused = {}
    for row in matrix[1:]:
        truth, counts = row[0], [number(cell) for cell in row[1:]]
        wrong = sorted(((count, label) for count, label in zip(counts, labels) if label != truth and count), reverse=True)
        # Only a clear winner of at least 2 windows: a tie of single mistakes says nothing.
        if wrong and wrong[0][0] >= 2 and (len(wrong) == 1 or wrong[0][0] > wrong[1][0]):
            count, label = wrong[0]
            confused[truth] = {"label": label, "count": count, "of": sum(counts)}
    return lab, confused


def room_results(report):
    """The places the model never trained on, the per-place table, and the lab scores after the retrain."""
    rooms = section(report, "Training on room recordings")
    header = re.search(r"Result on (\d{4}-\d{2}-\d{2}) \(([\d,]+) room detections: ([^)]+)\)", rooms)
    lab = re.search(r"clean ([\d.]+)%, stress ([\d.]+)%", rooms)
    threshold = re.search(r"threshold is now ([\d.]+)", rooms)
    if not (header and lab):
        raise ValueError("The room section has no result line or lab scores.")
    places = []
    for row in table_starting(rooms, "Held-out place")[1:]:
        if row[1] not in PLACE_LABELS:
            raise ValueError(f"Unknown class name {row[1]!r} in the room table: add it to PLACE_LABELS.")
        places.append(
            {
                "place": row[0],
                "class": PLACE_LABELS[row[1]],
                "label": row[1],
                "detections": number(row[2]),
                "lab_only": share(row[3]),
                "with_other_places": share(row[4]),
            }
        )
    return {
        "date": header.group(1),
        "detections": number(header.group(2)),
        "places_text": header.group(3).strip(),
        "lab_clean": round(float(lab.group(1)) / 100, 4),
        "lab_stress": round(float(lab.group(2)) / 100, 4),
        "threshold_in_report": float(threshold.group(1)) if threshold else None,
        "results": places,
    }


def pct(value):
    return f"{value * 100:.1f}%".replace(".0%", "%")


def tier_and_note(lab, places, confused, name):
    if not lab and not places:
        return reliability.NOT_TESTED, f"{name} was not in the test data, so it has no score yet."
    held_up = [entry["with_other_places"] >= WELL_TESTED_ACCURACY for entry in places]
    stress_ok = bool(lab) and lab["stress_accuracy"] >= WELL_TESTED_ACCURACY
    tier = reliability.WELL_TESTED if stress_ok and places and all(held_up) else reliability.LIMITED
    parts = []
    if lab:
        parts.append(f"Lab: {pct(lab['clean_accuracy'])} clean, {pct(lab['stress_accuracy'])} under stress")
    if places:
        parts.append(
            "at places it never trained on: "
            + ", ".join(f"{entry['place']} {pct(entry['with_other_places'])} ({entry['detections']})" for entry in places)
        )
    else:
        parts.append("not yet checked at a place it never trained on")
    note = "; ".join(parts) + "."
    if confused:
        note += f" Most often taken for {NAMES.get(confused['label'], confused['label'])} under stress."
    return tier, note


def previous_model(path=PREVIOUS):
    """A short note on the previous model, from its own generated file."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    head = data.get("headline") or {}
    return {
        "name": "Odon's wave-5 classifiers (mod-classifier/)",
        "model": head.get("model"),
        "window_accuracy": head.get("window_accuracy"),
        "test_windows": head.get("test_windows"),
        "created": head.get("created"),
        "note": "Trained and tested on public and lab datasets, not on our own places. No longer used by the demo.",
        "file": "data/context/model_reliability_w5.json",
    }


def build(meta, report):
    lab, confused = lab_results(report)
    rooms = room_results(report)
    classes = {}
    for name in meta["coarse_classes"]:
        places = [entry for entry in rooms["results"] if entry["class"] == name]
        tier, note = tier_and_note(lab.get(name), places, confused.get(name), NAMES.get(name, name))
        classes[name] = {
            "name": NAMES.get(name, name),
            "tier": tier,
            "note": note,
            "lab": lab.get(name),
            "most_confused_with": confused.get(name),
            "places": places,
            # Every recording, lab and rooms, came from the HackRF at 20 MS/s.
            "training_rate_hz": {"min": RADIO["sample_rate_hz"], "max": RADIO["sample_rate_hz"]},
            "datasets": ["lab"] + (["rooms"] if places else []),
        }
    return {
        "generated_by": "scripts/build_classifier_reliability.py",
        "model": {
            "name": "Room-trained signal classifier",
            "path": "models/signal-classifier/",
            "trained_on": meta.get("trained_on"),
            "threshold": meta.get("threshold"),
            "classes": list(meta["coarse_classes"]) + ["unknown"],
            "radio": RADIO,
        },
        "headline": {
            "lab_clean_accuracy": rooms["lab_clean"],
            "lab_stress_accuracy": rooms["lab_stress"],
            "room_detections": rooms["detections"],
            "places": rooms["places_text"],
            "date": rooms["date"],
        },
        "tier_rule": (
            f"well tested: at least {pct(WELL_TESTED_ACCURACY)} under stress in the lab and at every place it never "
            "trained on; limited: tested, but not both; not tested: no test data"
        ),
        "classes": classes,
        "unknown": f"Below {meta.get('threshold')} confidence, the answer is unknown instead of a guess.",
        "datasets": SOURCES,
        "previous_model": previous_model(),
        "sources": {"meta": "models/signal-classifier/meta.json", "report": str(REPORT.relative_to(ROOT)).replace("\\", "/")},
    }


def build_radios(built):
    return {
        "generated_by": "scripts/build_classifier_reliability.py",
        "rule": "The model was trained only on HackRF recordings at 20 MS/s; other radios are untested.",
        "radios": [RADIO],
        # No usual widths: the classes are lab imitations (finetune/README.md), so no radio check by width.
        "signal_bandwidth_hz": {},
        "compatibility": {
            name: {
                RADIO["id"]: {
                    "status": reliability.SUPPORTED,
                    "reason": f"Trained and tested on {RADIO['name']} recordings at 20 MS/s.",
                }
            }
            for name in built["classes"]
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--meta", type=Path, default=META)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    meta = json.loads(args.meta.read_text(encoding="utf-8"))
    built = build(meta, args.report.read_text(encoding="utf-8"))
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "model_reliability.json").write_text(json.dumps(built, indent=2) + "\n", encoding="utf-8")
    (args.out / "radios.json").write_text(json.dumps(build_radios(built), indent=2) + "\n", encoding="utf-8")
    for name, entry in built["classes"].items():
        print(f"{name:13} {entry['tier']:12} {entry['note']}")


if __name__ == "__main__":
    main()
