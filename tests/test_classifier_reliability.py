import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_classifier_reliability as build  # noqa: E402

REPORT = r"""
## Signal classifier (RadioHound)

### Results

| class | clean: windows | clean: accuracy | stress: windows | stress: accuracy |
|---|---|---|---|---|
| bluetooth | 80 | 100.0% | 61 | 98.4% |
| cellular | 120 | 100.0% | 63 | 61.9% |
| **all** | 200 | **99.0%** | 124 | **80.0%** |

| true \ predicted | bluetooth | cellular | noise |
|---|---|---|---|
| **bluetooth** | 60 | 1 | · |
| **cellular** | · | 39 | 10 |

### Training on room recordings

Result on 2026-12-02 (1,000 room detections: bedroom overnight, library):

| Held-out place | Class | n | Lab only | Lab + other places |
|---|---|---|---|---|
| bedroom | BLE | 539 | 90.7% | 98.0% |
| library | LTE | 20 | 10.0% | 50.0% |

The lab test groups did not move (clean 99.0%, stress 85.1%), and the threshold is now
0.52.

## Files
"""
META = {"coarse_classes": ["bluetooth", "carrier", "cellular"], "threshold": 0.52, "trained_on": "lab and rooms"}


def built():
    return build.build(META, REPORT)


def test_numbers_come_from_the_report_tables():
    found = built()
    assert found["classes"]["bluetooth"]["lab"] == {
        "clean_windows": 80,
        "clean_accuracy": 1.0,
        "stress_windows": 61,
        "stress_accuracy": 0.984,
    }
    assert found["classes"]["cellular"]["places"] == [
        {"place": "library", "class": "cellular", "label": "LTE", "detections": 20, "lab_only": 0.1, "with_other_places": 0.5}
    ]
    assert found["headline"] == {
        "lab_clean_accuracy": 0.99,
        "lab_stress_accuracy": 0.851,
        "room_detections": 1000,
        "places": "bedroom overnight, library",
        "date": "2026-12-02",
    }
    assert found["model"]["threshold"] == 0.52
    assert found["model"]["classes"] == ["bluetooth", "carrier", "cellular", "unknown"]


def test_tiers_need_stress_and_every_new_place():
    classes = built()["classes"]
    assert classes["bluetooth"]["tier"] == "well_tested"
    assert classes["cellular"]["tier"] == "limited"
    assert classes["carrier"]["tier"] == "not_tested"


def test_most_confused_needs_a_clear_winner():
    classes = built()["classes"]
    assert classes["cellular"]["most_confused_with"] == {"label": "noise", "count": 10, "of": 49}
    assert classes["bluetooth"]["most_confused_with"] is None  # one window is not a pattern


def test_an_unknown_class_name_in_the_place_table_stops_the_build():
    with pytest.raises(ValueError, match="PLACE_LABELS"):
        build.build(META, REPORT.replace("| BLE |", "| Zigbee |"))


def test_the_previous_model_is_a_short_note():
    note = build.previous_model()
    assert note["model"] == "cnn2d_v1_w5" and note["window_accuracy"] == 0.9144


def test_committed_files_match_a_fresh_build(tmp_path):
    build.main(["--out", str(tmp_path)])
    for name in ("model_reliability.json", "radios.json"):
        fresh = json.loads((tmp_path / name).read_text(encoding="utf-8"))
        committed = json.loads((ROOT / "data" / "context" / name).read_text(encoding="utf-8"))
        assert fresh == committed, f"data/context/{name} is stale: rerun python scripts/build_classifier_reliability.py"
