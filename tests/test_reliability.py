import importlib.util
import json
from pathlib import Path

import pytest

from pipeline import reliability
from pipeline.context import build_context, build_site_report
from pipeline.lookup import check_all

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("build_reliability", ROOT / "scripts" / "build_reliability.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


# --- the rules -------------------------------------------------------------


@pytest.mark.parametrize(
    ("recordings", "recall", "expected"),
    [
        (0, None, "not_tested"),
        (0, 0.99, "not_tested"),
        (1, 1.0, "limited"),
        (9, 0.99, "limited"),
        (10, 0.85, "well_tested"),
        (10, 0.849, "limited"),
        (56, 0.98, "well_tested"),
    ],
)
def test_tier_follows_the_recording_and_recall_bars(recordings, recall, expected):
    assert reliability.tier(recordings, recall) == expected


def test_compatibility_needs_both_bandwidth_and_training_rate():
    assert reliability.compatibility("Wi-Fi", 20e6, 20e6, 20e6)["status"] == "supported"
    partial = reliability.compatibility("Bluetooth", 2e6, 30e6, 20e6, "HackRF One")
    assert partial["status"] == "partial" and "30 MS/s" in partial["reason"]
    too_wide = reliability.compatibility("Wi-Fi", 20e6, 20e6, 2.4e6, "RTL-SDR")
    assert too_wide["status"] == "not_supported" and "20 MHz" in too_wide["reason"]
    assert reliability.compatibility("X", 1e6, None, 20e6)["status"] == "partial"


# --- the build script on a small made-up manifest ---------------------------


def window(label, recording, split, rate, real=True, dataset="ds_a", licence="CC BY 4.0"):
    return {
        "label": label,
        "recording_id": recording,
        "dataset": dataset,
        "split": split,
        "is_real": real,
        "native_rate_hz": rate,
        "license": licence,
    }


def metrics(recalls, confusion=None):
    window = {"per_class": {name: {"recall": value} for name, value in recalls.items()}}
    if confusion:
        window["confusion"] = confusion
    return {"classes": CLASSES, "splits": {"test": {"window": window}}}


CLASSES = ["wifi", "bluetooth", "pulsed_radar"]


ROWS = (
    # wifi: 12 real test recordings, trained at 20 and 40 MS/s.
    [window("wifi", f"t{i}", "test", 20e6) for i in range(12)]
    + [window("wifi", f"t{i}", "test", 20e6) for i in range(3)]  # more windows, same recordings
    + [window("wifi", "a", "train", 40e6), window("wifi", "b", "train", 20e6, dataset="ds_b", licence="NIST open licence (https://www.nist.gov/open/license)")]
    # bluetooth: 2 real test recordings plus a synthetic one that must not count.
    + [window("bluetooth", "x", "test", 30e6), window("bluetooth", "y", "test", 30e6)]
    + [window("bluetooth", "sim", "test", 30e6, real=False), window("bluetooth", "z", "train", 30e6)]
    # pulsed_radar: simulated only.
    + [window("pulsed_radar", "p", "train", 10e6, real=False), window("pulsed_radar", "q", "test", 10e6, real=False)]
)
ROUTING = {
    "classes": ["wifi", "bluetooth", "pulsed_radar"],
    "fallback_model": "cnn2d_v1_w5",
    "routes": {"band": {"ism_2400": {"model": "baseline_lightgbm_v1_w5", "classes_seen": ["wifi", "bluetooth"], "val_windows": 100}}},
}
METRICS = {
    "cnn2d_v1_w5": {
        **metrics({"wifi": 0.70, "bluetooth": 0.9}),
        "headline": {"window_accuracy": 0.91444, "n_windows": 120},
        "meta": {"created": "2026-11-13T02:03:23+00:00"},
    },
    # Rows are the true class, columns the prediction (CLASSES order).
    "baseline_lightgbm_v1_w5": metrics({"wifi": 0.95, "bluetooth": 0.99}, [[95, 4, 1], [1, 99, 0], [0, 0, 0]]),
    "baseline_knn_v1_w5": metrics({"wifi": 0.5}),
}


def test_script_counts_real_test_recordings_and_picks_the_routed_model():
    classes = build.build_reliability(METRICS, ROUTING, ROWS)["classes"]
    wifi = classes["wifi"]
    assert wifi["test_recordings"] == 12
    assert wifi["routed_model"] == "baseline_lightgbm_v1_w5" and wifi["tier_recall"] == 0.95
    assert wifi["recall"] == {"cnn2d_v1_w5": 0.7, "baseline_lightgbm_v1_w5": 0.95, "baseline_knn_v1_w5": 0.5}
    assert wifi["tier"] == "well_tested"
    assert wifi["datasets"] == ["ds_a", "ds_b"]
    assert wifi["licences"] == {"ds_a": "CC BY 4.0", "ds_b": "NIST open licence (https://www.nist.gov/open/license)"}
    assert wifi["native_rate_hz"] == {"min": 20e6, "max": 40e6}
    assert wifi["training_rate_hz"] == {"min": 20e6, "max": 40e6}
    assert wifi["recordings"] == {"real": 14, "synthetic": 0}
    assert "12 real test recordings" in wifi["note"] and "95 times in 100" in wifi["note"]

    bluetooth = classes["bluetooth"]
    assert bluetooth["test_recordings"] == 2  # the synthetic test recording is left out
    assert bluetooth["recordings"] == {"real": 3, "synthetic": 1}
    assert bluetooth["tier"] == "limited" and bluetooth["note"].startswith("Only 2 real test recordings")


def test_script_marks_a_simulated_only_class_not_tested_and_falls_back_to_the_default_model():
    radar = build.build_reliability(METRICS, ROUTING, ROWS)["classes"]["pulsed_radar"]
    assert radar["tier"] == "not_tested" and radar["test_recordings"] == 0
    assert radar["routed_model"] == "cnn2d_v1_w5" and radar["tier_recall"] is None
    assert radar["recordings"] == {"real": 0, "synthetic": 2}
    assert "only simulated" in radar["note"]
    assert radar["real_or_simulated"] == "simulated"
    assert radar["best_recall"] is None and radar["most_confused_with"] is None


def test_script_adds_confusion_best_score_data_kind_and_training_windows():
    built = build.build_reliability(METRICS, ROUTING, ROWS)
    wifi, bluetooth = built["classes"]["wifi"], built["classes"]["bluetooth"]
    # From the routed model's (LightGBM's) confusion row: 4 of 100 Wi-Fi windows called Bluetooth.
    assert wifi["most_confused_with"] == {"class": "bluetooth", "name": "Bluetooth", "share": 0.04}
    assert bluetooth["most_confused_with"] == {"class": "wifi", "name": "Wi-Fi", "share": 0.01}
    assert wifi["best_recall"] == {"model": "baseline_lightgbm_v1_w5", "recall": 0.95}
    assert wifi["training_windows"] == 2 and bluetooth["training_windows"] == 1
    assert wifi["real_or_simulated"] == "real" and bluetooth["real_or_simulated"] == "both"
    assert built["run"] == "w5"
    assert built["headline"] == {
        "model": "cnn2d_v1_w5",
        "window_accuracy": 0.9144,
        "test_windows": 120,
        "created": "2026-11-13T02:03:23+00:00",
    }
    assert built["datasets"]["ds_a"] == {
        "real_or_simulated": "both",
        "licence": "CC BY 4.0",
        "open_licence": True,
        "classes": ["bluetooth", "pulsed_radar", "wifi"],
    }
    assert built["datasets"]["ds_b"]["open_licence"] is True


def test_most_confused_with_needs_a_confusion_matrix_and_a_mistake():
    assert build.most_confused_with(None, "wifi") is None
    assert build.most_confused_with(metrics({"wifi": 1.0}), "wifi") is None
    perfect = metrics({"wifi": 1.0}, [[10, 0, 0], [0, 5, 0], [0, 0, 0]])
    assert build.most_confused_with(perfect, "wifi") is None
    assert build.most_confused_with(perfect, "pulsed_radar") is None  # no test windows
    assert build.most_confused_with(perfect, "lora") is None  # not a class of this model


def test_script_radio_table_uses_the_widest_bandwidth_and_lowest_training_rate():
    radios = build.build_radios(build.build_reliability(METRICS, ROUTING, ROWS))
    assert {radio["id"] for radio in radios["radios"]} == {"hackrf_one", "rtl_sdr", "usrp_b205mini"}
    table = radios["compatibility"]
    assert {radio: check["status"] for radio, check in table["wifi"].items()} == {
        "hackrf_one": "supported",
        "rtl_sdr": "not_supported",
        "usrp_b205mini": "supported",
    }
    # Bluetooth fits in 20 MS/s but was only trained at 30 MS/s.
    assert table["bluetooth"]["hackrf_one"]["status"] == "partial"
    assert table["bluetooth"]["usrp_b205mini"]["status"] == "supported"
    assert "lora" not in table  # no LoRa in this made-up manifest
    assert radios["signal_bandwidth_hz"]["bluetooth"] == {"min": 1e6, "max": 2e6, "text": "1-2 MHz"}


def test_committed_files_match_a_fresh_build(tmp_path):
    if not build.MANIFEST.exists():
        pytest.skip("mod-classifier manifest not present")
    build.main(["--out", str(tmp_path)])
    for name in ("model_reliability_w5.json", "radios_w5.json"):
        fresh = json.loads((tmp_path / name).read_text(encoding="utf-8"))
        committed = json.loads((ROOT / "data" / "context" / name).read_text(encoding="utf-8"))
        assert fresh == committed, f"data/context/{name} is stale: rerun python scripts/build_reliability.py"



def test_committed_reliability_has_the_expected_tiers():
    classes = json.loads(reliability.RELIABILITY_W5_FILE.read_text(encoding="utf-8"))["classes"]
    assert classes["wifi"]["tier"] == "well_tested"
    assert classes["pulsed_radar"]["tier"] == "not_tested"
    assert all(entry["tier"] in reliability.TIERS for entry in classes.values())


def test_committed_known_issues_name_their_source_and_a_valid_status():
    issues = reliability.load_known_issues(reliability.KNOWN_ISSUES_W5_FILE)
    assert issues["source"] == "Gabriel's wave 5 data audit, 2026-11-16"
    ids = [issue["id"] for issue in issues["issues"]]
    assert len(ids) == len(set(ids)) == 6
    for issue in issues["issues"]:
        assert issue["status"] in issues["statuses"] == ["open", "in_progress", "fixed"]
        assert issue["title"] and issue["detail"] and issue["fix"]


def test_known_issues_missing_file_is_none(tmp_path):
    assert reliability.load_known_issues(tmp_path / "nope.json") is None


# --- describe() and context.py ----------------------------------------------


# The wave-5 files: their classes (LoRa, other_ism) and three radios exercise every rule.
DATA = reliability._load(reliability.RELIABILITY_W5_FILE, reliability.RADIOS_W5_FILE)


def test_describe_gives_tier_and_note_and_radio_check_when_the_rate_is_known():
    plain = reliability.describe("wifi", data=DATA)
    assert plain["tier"] == "well_tested" and plain["note"] and "compatibility" not in plain
    on_rtl = reliability.describe("wifi", 2.4e6, data=DATA)
    assert on_rtl["compatibility"]["status"] == "not_supported"
    assert on_rtl["compatibility"]["radio"] == "rtl_sdr"
    odd_rate = reliability.describe("lora", 5e6, data=DATA)["compatibility"]
    assert odd_rate["radio"] is None and odd_rate["status"] == "supported"
    assert reliability.describe(None) is None
    assert reliability.describe("unknown", data=DATA)["tier"] is None


OBSERVATIONS = [
    {"id": "a", "center_frequency_hz": 2437e6, "bandwidth_hz": 20e6, "modulation": "OFDM", "hopping": False},
    {"id": "b", "center_frequency_hz": 2441e6, "bandwidth_hz": 1e6, "modulation": "GFSK", "hopping": True},
]


def rows(extra=None):
    extra = extra or {}
    return [
        {"id": o["id"], "state": "s.", "answers": {}, "lookup": result, **extra.get(o["id"], {})}
        for o, result in zip(OBSERVATIONS, check_all(OBSERVATIONS))
    ]


def test_site_report_is_unchanged_without_signal_class():
    report = build_site_report(rows())
    assert all("classifier" not in item for item in report["signals"] + report["flagged"])
    assert set(report["signals"][0]) == {
        "id", "group", "title", "kind", "reason", "check_next", "protected", "frequency_hz", "band"
    }
    assert "Signal classifier" not in build_context({"knowledge": "k", "data": "d"}, {}, rows(), 2)


def test_site_report_adds_reliability_only_to_classified_signals():
    report = build_site_report(rows({"a": {"signal_class": "bluetooth", "sample_rate_hz": 20e6}}))
    by_id = {item["id"]: item for item in report["signals"]}
    assert by_id["a"]["classifier"]["tier"] == "well_tested"
    # The room-trained model lists no usual widths, so no radio check by width.
    assert "compatibility" not in by_id["a"]["classifier"]
    assert "classifier" not in by_id["b"]


def test_chat_context_says_how_far_to_trust_each_class():
    text = build_context(
        {"knowledge": "k", "data": "d"}, {}, rows({"a": {"signal_class": "cellular"}, "b": {"signal_class": "cellular"}}), 2
    )
    assert "Signal classifier" in text
    assert "- cellular (a, b): limited." in text
    assert "a hint, not a finding" in text


# --- placeholder classes in the demo files -----------------------------------

from context_sources import placeholder_classes as placeholders  # noqa: E402


@pytest.mark.parametrize(
    ("mhz", "width_mhz", "expected"),
    [
        (2437, 20, "wifi"),
        (2441, 1, "bluetooth"),
        (2450, 0.3, None),  # too narrow for Bluetooth, too narrow for Wi-Fi
        (2442.5, 8, None),  # between the two
        (433.92, 0.2, "other_ism"),
        (915, 0.5, "other_ism"),
        (915, 26, None),  # wide noise over the sensor band is not a sensor
        (868.3, 0.125, "lora"),
        (1575.42, 10, "gnss_jammer"),
        (5780, 20, "drone_link"),
        (100, 0.2, None),
    ],
)
def test_placeholder_class_follows_band_and_width(mhz, width_mhz, expected):
    row = {"center_frequency_hz": mhz * 1e6, "bandwidth_hz": width_mhz * 1e6}
    assert placeholders.placeholder_class(row) == expected


def test_annotate_never_touches_a_real_classifier_result():
    real = {"center_frequency_hz": 2437e6, "bandwidth_hz": 20e6, "signal_class": "drone_link", "class_confidence": 0.81}
    assert placeholders.annotate(dict(real)) == real
    marked = placeholders.annotate({"center_frequency_hz": 2437e6, "bandwidth_hz": 20e6})
    assert marked["signal_class"] == "wifi" and marked["class_source"] == "placeholder" and marked["class_confidence"] is None


@pytest.mark.parametrize(
    "path", ["observations-site-demo.jsonl", "scenes/normal.jsonl", "scenes/drone.jsonl", "scenes/jamming.jsonl"]
)
def test_demo_files_carry_the_placeholder_classes(path):
    # Rerun python -m context_sources.placeholder_classes / context_sources.scenarios after changing the rule.
    lines = (ROOT / "data" / path).read_text(encoding="utf-8").splitlines()
    rows = [json.loads(line) for line in lines if line.strip()]
    assert rows == [placeholders.annotate(dict(row)) for row in rows]
    assert all(row.get("class_source") == "placeholder" for row in rows if "signal_class" in row)


def test_report_marks_placeholder_classes_and_not_real_ones():
    report = build_site_report(
        rows({"a": {"signal_class": "wifi", "class_source": "placeholder"}, "b": {"signal_class": "bluetooth"}})
    )
    by_id = {item["id"]: item for item in report["signals"]}
    assert by_id["a"]["classifier"]["source"] == "placeholder"
    assert "source" not in by_id["b"]["classifier"]


# --- licence warning -----------------------------------------------------------


def test_licence_warning_comes_from_training_data_licences():
    closed = [window("other_ism", "r", "train", 1e6, dataset="rtl_433", licence="none stated")]
    open_test_only = [window("other_ism", "s", "test", 1e6, dataset="ds_c", licence="none stated")]
    classes = build.build_reliability(METRICS, ROUTING, ROWS + closed + open_test_only)["classes"]
    warning = classes["other_ism"]["licence_warning"]
    assert warning["text"] == "Training data not licensed for sharing; being replaced."
    assert warning["datasets"] == ["rtl_433"]  # ds_c is only in the test split
    assert warning["issues"] == {"rtl_433": "https://github.com/merbanan/rtl_433_tests/issues/279"}
    assert "licence_warning" not in classes["wifi"]  # CC BY 4.0 and NIST are open


def test_licence_warning_clears_when_the_training_data_is_open():
    retrained = [window("other_ism", "r", "train", 1e6, dataset="new_open_set", licence="CC BY 4.0")]
    assert "licence_warning" not in build.build_reliability(METRICS, ROUTING, ROWS + retrained)["classes"]["other_ism"]


def test_committed_reliability_warns_only_about_other_ism():
    classes = json.loads(reliability.RELIABILITY_W5_FILE.read_text(encoding="utf-8"))["classes"]
    assert [name for name, entry in classes.items() if "licence_warning" in entry] == ["other_ism"]
