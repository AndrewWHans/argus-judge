"""Build data/context/model_reliability_w5.json and radios_w5.json from the wave-5 classifier runs.

The wave-5 models (mod-classifier/) are the previous model: the demo now uses the room-trained
classifier in models/signal-classifier/ (scripts/build_classifier_reliability.py). These files
stay so the Data page can name the previous model and its score.

    python scripts/build_reliability.py

Reads, from mod-classifier/:
- runs/crc/{cnn2d_v1_w5,baseline_lightgbm_v1_w5,baseline_knn_v1_w5}/metrics.json:
  per-class recall and the confusion matrix on the test split (splits.test.window),
  the headline accuracy and the run date;
- runs/crc/routing_w5.json: which model handles which band;
- data/manifest_w5.jsonl.gz: every window, with its class, dataset, recording,
  split, real/synthetic flag, native sample rate and licence.

Per class it writes the number of real test recordings, recall per model and the
best of them, the routed model (the one the routing table picks for the bands where
the class appears; its recall sets the tier), what the routed model most often
mistakes the class for (from its test confusion matrix), datasets, whether the
recordings are real or simulated, real and synthetic recording counts, training
windows, native sample rates (all data and training only), the licence of each
dataset, a tier and a one-line note. It also writes the run, the headline test
accuracy of the CNN, and per dataset whether it is real or simulated and its licence.

radios.json lists three radios and the usual width of each class, and works out per
class and radio whether it is supported (rules in pipeline/reliability.py).
"""

import argparse
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.reliability import (  # noqa: E402  (needs the repo root on the path)
    LIMITED,
    NOT_TESTED,
    WELL_TESTED,
    WELL_TESTED_MIN_RECALL,
    WELL_TESTED_MIN_RECORDINGS,
    compatibility,
    tier,
)

CLASSIFIER = ROOT / "mod-classifier"
RUNS = CLASSIFIER / "runs" / "crc"
MANIFEST = CLASSIFIER / "data" / "manifest_w5.jsonl.gz"
OUT = ROOT / "data" / "context"
MODELS = ("cnn2d_v1_w5", "baseline_lightgbm_v1_w5", "baseline_knn_v1_w5")
RUN = "w5"
# The model whose test accuracy is the headline figure.
HEADLINE_MODEL = MODELS[0]

NAMES = {
    "wifi": "Wi-Fi",
    "bluetooth": "Bluetooth",
    "drone_link": "Drone link",
    "gnss_jammer": "GPS jammer",
    "lora": "LoRa",
    "other_ism": "Other sensors and remotes",
    "pulsed_radar": "Pulsed radar",
    "background": "Background (no signal)",
}

# Hand-entered: three radios people actually use, by their maximum sample rate.
RADIOS = [
    {"id": "hackrf_one", "name": "HackRF One", "sample_rate_hz": 20e6},
    {"id": "rtl_sdr", "name": "RTL-SDR / RadioHound node", "sample_rate_hz": 2.4e6},
    {"id": "usrp_b205mini", "name": "USRP B205mini", "sample_rate_hz": 56e6},
]
# Usual width of each class, as a range (min, max) in Hz. Compatibility uses the max.
SIGNAL_BANDWIDTH_HZ = {
    "wifi": (20e6, 20e6),
    "bluetooth": (1e6, 2e6),
    "drone_link": (10e6, 20e6),
    "gnss_jammer": (2e6, 20e6),
    "lora": (0.125e6, 0.5e6),
    "other_ism": (0.0, 1e6),
    "pulsed_radar": (7e6, 7e6),
}
BANDWIDTH_TEXT = {
    "wifi": "20 MHz",
    "bluetooth": "1-2 MHz",
    "drone_link": "10-20 MHz",
    "gnss_jammer": "2-20 MHz",
    "lora": "0.125-0.5 MHz",
    "other_ism": "under 1 MHz",
    "pulsed_radar": "about 7 MHz",
}


# Licences that allow training and sharing. Anything else (including "none stated") gets a warning.
OPEN_LICENCE = re.compile(r"^(CC[ -]?BY|CC0|NIST open licen[cs]e|MIT|Apache|BSD|GPL|public domain)", re.IGNORECASE)
# Where the licence question for a dataset is being tracked, if anywhere.
LICENCE_ISSUES = {"rtl_433": "https://github.com/merbanan/rtl_433_tests/issues/279"}
LICENCE_WARNING = "Training data not licensed for sharing; being replaced."


def licence_warning(licences, training_datasets):
    """A warning when any dataset this class trained on lacks an open licence, else None."""
    closed = sorted(
        dataset
        for dataset in training_datasets
        if not all(OPEN_LICENCE.match(text.strip()) for text in licences.get(dataset, {"not stated"}))
    )
    if not closed:
        return None
    return {
        "text": LICENCE_WARNING,
        "datasets": closed,
        "licences": {dataset: "; ".join(sorted(licences[dataset])) for dataset in closed},
        "issues": {dataset: LICENCE_ISSUES[dataset] for dataset in closed if dataset in LICENCE_ISSUES},
    }


def read_manifest(path=MANIFEST):
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def class_stats(rows):
    """Aggregate manifest windows into per-class recording counts, datasets, rates and licences."""
    stats = defaultdict(
        lambda: {
            "test": set(),
            "real": set(),
            "synthetic": set(),
            "datasets": set(),
            "training_datasets": set(),
            "rates": [],
            "training_rates": [],
            "training_windows": 0,
        }
    )
    licences = defaultdict(set)
    datasets = defaultdict(lambda: {"classes": set(), "real": False, "synthetic": False})
    for row in rows:
        entry = stats[row["label"]]
        recording = (row["dataset"], row["recording_id"])
        entry["real" if row["is_real"] else "synthetic"].add(recording)
        # Only real recordings count as tested: synthetic test windows say little about the field.
        if row["split"] == "test" and row["is_real"]:
            entry["test"].add(recording)
        entry["datasets"].add(row["dataset"])
        entry["rates"].append(row["native_rate_hz"])
        if row["split"] == "train":
            entry["training_windows"] += 1
            entry["training_rates"].append(row["native_rate_hz"])
            entry["training_datasets"].add(row["dataset"])
        licences[row["dataset"]].add(row.get("license") or "not stated")
        datasets[row["dataset"]]["classes"].add(row["label"])
        datasets[row["dataset"]]["real" if row["is_real"] else "synthetic"] = True
    return stats, licences, datasets


def tier_models(routing):
    """Per class, the model the routing table uses most for the bands where the class is seen."""
    weight = defaultdict(lambda: defaultdict(int))
    for route in routing.get("routes", {}).get("band", {}).values():
        for name in route.get("classes_seen", []):
            weight[name][route["model"]] += route.get("val_windows", 0)
    chosen = {name: max(models, key=models.get) for name, models in weight.items()}
    return chosen, routing.get("fallback_model", MODELS[0])


def real_or_simulated(real, synthetic):
    """'real', 'simulated' or 'both', from whether there is any real and any synthetic data."""
    if real and synthetic:
        return "both"
    return "real" if real else "simulated"


def most_confused_with(metrics, name):
    """The class this model most often predicts instead of `name` on the test split, and how often.

    From the test confusion matrix (rows: true class, columns: predicted). None when the class
    has no test windows or the model never got it wrong.
    """
    if not metrics:
        return None
    classes = metrics.get("classes")
    confusion = metrics.get("splits", {}).get("test", {}).get("window", {}).get("confusion")
    if not classes or not confusion or name not in classes:
        return None
    row = confusion[classes.index(name)]
    total = sum(row)
    wrong = [(count, other) for other, count in zip(classes, row) if other != name and count > 0]
    if not total or not wrong:
        return None
    count, other = max(wrong)
    return {"class": other, "name": NAMES.get(other, other), "share": round(count / total, 4)}


def best_recall(recall):
    """The model with the highest test recall for a class, or None when no model was scored on it."""
    scored = [(value, model) for model, value in recall.items() if value is not None]
    if not scored:
        return None
    value, model = max(scored)
    return {"model": model, "recall": round(value, 4)}


def _pct(recall):
    return round(recall * 100)


def note(name, tier_name, test_recordings, recall, real, synthetic):
    """One plain sentence for a non-expert."""
    if tier_name == NOT_TESTED:
        if not real and synthetic:
            return f"No real test recordings: {name} was only simulated, so we cannot say how well it works in the field."
        return f"No real test recordings for {name}, so we cannot say how well it works."
    recordings = f"{test_recordings} real test recording{'s' if test_recordings != 1 else ''}"
    if tier_name == WELL_TESTED:
        return f"Checked on {recordings}: it recognised {name} about {_pct(recall)} times in 100."
    if test_recordings < WELL_TESTED_MIN_RECORDINGS:
        return (
            f"Only {recordings}, so its score ({_pct(recall)} in 100) is a rough guide, not a promise."
        )
    return f"Checked on {recordings}, but it recognised {name} only about {_pct(recall)} times in 100."


def build_reliability(metrics_by_model, routing, rows):
    stats, licences, datasets = class_stats(rows)
    chosen, fallback = tier_models(routing)
    per_model = {model: metrics["splits"]["test"]["window"]["per_class"] for model, metrics in metrics_by_model.items()}
    names = list(routing.get("classes") or []) or sorted(stats)
    for name in sorted(stats):
        if name not in names:
            names.append(name)

    classes = {}
    for name in names:
        entry = stats.get(name)
        if entry is None:
            continue
        recall = {model: per_model[model].get(name, {}).get("recall") for model in per_model}
        model = chosen.get(name, fallback)
        if recall.get(model) is None:
            model = fallback
        tier_recall = recall.get(model)
        real, synthetic = len(entry["real"]), len(entry["synthetic"])
        test_recordings = len(entry["test"])
        tier_name = tier(test_recordings, tier_recall)
        display = NAMES.get(name, name)
        classes[name] = {
            "name": display,
            "test_recordings": test_recordings,
            "recall": {model_name: None if value is None else round(value, 4) for model_name, value in recall.items()},
            "best_recall": best_recall(recall),
            # The model the routing table uses for this class; its recall sets the tier.
            "routed_model": model,
            "tier_recall": None if tier_recall is None else round(tier_recall, 4),
            "most_confused_with": most_confused_with(metrics_by_model.get(model), name),
            "datasets": sorted(entry["datasets"]),
            "real_or_simulated": real_or_simulated(real, synthetic),
            "recordings": {"real": real, "synthetic": synthetic},
            "training_windows": entry["training_windows"],
            "native_rate_hz": {"min": min(entry["rates"]), "max": max(entry["rates"])},
            "training_rate_hz": {
                "min": min(entry["training_rates"]) if entry["training_rates"] else None,
                "max": max(entry["training_rates"]) if entry["training_rates"] else None,
            },
            "licences": {dataset: "; ".join(sorted(licences[dataset])) for dataset in sorted(entry["datasets"])},
            "tier": tier_name,
            "note": note(display, tier_name, test_recordings, tier_recall or 0.0, real, synthetic),
        }
        # Set from the licence strings, so it clears by itself once the class is retrained on open data.
        warning = licence_warning(licences, entry["training_datasets"])
        if warning:
            classes[name]["licence_warning"] = warning
    lead = metrics_by_model.get(HEADLINE_MODEL) or {}
    accuracy = (lead.get("headline") or {}).get("window_accuracy")
    return {
        "generated_by": "scripts/build_reliability.py",
        "run": RUN,
        "headline": {
            "model": HEADLINE_MODEL,
            "window_accuracy": None if accuracy is None else round(accuracy, 4),
            "test_windows": (lead.get("headline") or {}).get("n_windows"),
            "created": (lead.get("meta") or {}).get("created"),
        },
        "sources": {
            "metrics": [f"mod-classifier/runs/crc/{model}/metrics.json" for model in metrics_by_model],
            "routing": "mod-classifier/runs/crc/routing_w5.json",
            "manifest": "mod-classifier/data/manifest_w5.jsonl.gz",
        },
        "tier_rule": (
            f"{WELL_TESTED}: at least {WELL_TESTED_MIN_RECORDINGS} real test recordings and recall of at least "
            f"{WELL_TESTED_MIN_RECALL}; {LIMITED}: fewer recordings or lower recall; {NOT_TESTED}: no real "
            "test recordings. Recall is per test window, from the model the routing table uses for that class."
        ),
        "models": list(metrics_by_model),
        "routing_note": routing.get("note"),
        "classes": classes,
        "datasets": {
            dataset: {
                "real_or_simulated": real_or_simulated(found["real"], found["synthetic"]),
                "licence": "; ".join(sorted(licences[dataset])),
                "open_licence": all(OPEN_LICENCE.match(text.strip()) for text in licences[dataset]),
                "classes": sorted(found["classes"]),
                **({"issue": LICENCE_ISSUES[dataset]} if dataset in LICENCE_ISSUES else {}),
            }
            for dataset, found in sorted(datasets.items())
        },
    }


def build_radios(reliability):
    classes = reliability["classes"]
    table = {}
    for name, (_low, high) in SIGNAL_BANDWIDTH_HZ.items():
        entry = classes.get(name)
        if entry is None:
            continue
        table[name] = {
            radio["id"]: compatibility(
                entry["name"], high, entry["training_rate_hz"]["min"], radio["sample_rate_hz"], radio["name"]
            )
            for radio in RADIOS
        }
    return {
        "generated_by": "scripts/build_reliability.py",
        "rule": (
            "supported: the radio's sample rate covers the signal's widest usual bandwidth and the model was "
            "trained on recordings at that rate or lower; partial: only the bandwidth fits; not_supported: the "
            "signal is wider than the radio captures."
        ),
        "radios": RADIOS,
        "signal_bandwidth_hz": {
            name: {"min": low, "max": high, "text": BANDWIDTH_TEXT[name]} for name, (low, high) in SIGNAL_BANDWIDTH_HZ.items()
        },
        "compatibility": table,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=Path, default=RUNS)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)

    metrics = {model: json.loads((args.runs / model / "metrics.json").read_text(encoding="utf-8")) for model in MODELS}
    routing = json.loads((args.runs / "routing_w5.json").read_text(encoding="utf-8"))
    reliability = build_reliability(metrics, routing, read_manifest(args.manifest))
    radios = build_radios(reliability)

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "model_reliability_w5.json").write_text(json.dumps(reliability, indent=2) + "\n", encoding="utf-8")
    (args.out / "radios_w5.json").write_text(json.dumps(radios, indent=2) + "\n", encoding="utf-8")
    for name, entry in reliability["classes"].items():
        print(f"{name:13} {entry['tier']:12} {entry['test_recordings']:3} test recordings  {entry['note']}")


if __name__ == "__main__":
    main()
