import json
import re
from pathlib import Path

import pytest

from pipeline import lookup, review, risk

ROOT = Path(__file__).resolve().parents[1]
MILITARY, SHIP = "military_site_survey", "commercial_ship"


def facts_for(rows, profile=MILITARY, jamming=None, fields=None):
    bands, site = lookup.for_profile(profile, fields=fields)
    found = [review.signal_facts({"id": i, **row}, lookup.check(row, bands, site), bands, site) for i, row in enumerate(rows)]
    if jamming:
        found.append(review.jamming_facts(jamming, bands))
    return found


def summarize(rows, profile=MILITARY, jamming=None, fields=None):
    return risk.summarize(facts_for(rows, profile, jamming, fields), profile, fields or {}, "Test site")


def load_jsonl(path):
    return [json.loads(line) for line in (ROOT / path).read_text(encoding="utf-8").splitlines() if line.strip()]


DRONE_A = {"center_frequency_hz": 5.78e9, "bandwidth_hz": 10e6, "hopping": True, "remote_id": False}
DRONE_B = {"center_frequency_hz": 5.917e9, "bandwidth_hz": 10e6, "hopping": True, "remote_id": False}
GPS = {"center_frequency_hz": 1575.42e6, "bandwidth_hz": 2e6}
BEACON = {"center_frequency_hz": 406.05e6, "bandwidth_hz": 3e3}
BARRAGE = {"center_frequency_hz": 2441.75e6, "bandwidth_hz": 83.5e6}
RADAR_ODD = {"center_frequency_hz": 1300e6, "bandwidth_hz": 20e3, "modulation": "FM"}
AIS_ODD = {"center_frequency_hz": 161.975e6, "bandwidth_hz": 200e3, "modulation": "OFDM"}
MYSTERY = {"center_frequency_hz": 5.95e9, "bandwidth_hz": 1e6}
WIFI = {"center_frequency_hz": 2437e6, "bandwidth_hz": 20e6, "modulation": "OFDM", "hopping": False}
JAMMING = {"flagged": True, "band": {"min_hz": 902e6, "max_hz": 928e6}, "noise_rise_db": 18.0, "reason": "Noise rose."}

SCENES = [
    ("data/observations-site-demo.jsonl", None),
    ("data/scenes/normal.jsonl", None),
    ("data/scenes/drone.jsonl", None),
    ("data/scenes/jamming.jsonl", "data/scenes/jamming-assessment.json"),
]


def scene_summary(path, jamming_path, profile=MILITARY):
    jamming = json.loads((ROOT / jamming_path).read_text()) if jamming_path else None
    return summarize(load_jsonl(path), profile, jamming)


# --- The levels, the colour bar and the tiles agree -----------------------------------------


@pytest.mark.parametrize(("path", "jamming"), SCENES)
@pytest.mark.parametrize("profile", [MILITARY, SHIP])
def test_level_counts_match_the_signals_and_the_tiles(path, jamming, profile):
    found = scene_summary(path, jamming, profile)
    counts = {entry["level"]: entry["count"] for entry in found["levels"]}
    assert [entry["level"] for entry in found["levels"]] == list(risk.LEVELS)
    # The colour bar is these counts: every signal counted once.
    assert sum(counts.values()) == len(found["signals"])
    for level in risk.LEVELS:
        assert counts[level] == sum(signal["level"] == level for signal in found["signals"])
    # Each tile's colour is its worst level, and its number how many of its signals are at that level.
    for tile in found["tiles"]:
        mine = [signal for signal in found["signals"] if signal["kind"] == tile["kind"]]
        assert tile["count"] == len(mine)
        assert tile["level"] == min((signal["level"] for signal in mine), key=risk.LEVELS.index)
        assert tile["at_level"] == sum(signal["level"] == tile["level"] for signal in mine)
    assert sum(tile["count"] for tile in found["tiles"]) == len(found["signals"])
    # The rows cover every Act now and Check soon signal exactly once.
    for level in (risk.URGENT, risk.SOON):
        ids = [signal for row in found["rows"][level] for signal in row["signals"]]
        assert sorted(ids) == sorted(signal["id"] for signal in found["signals"] if signal["level"] == level)
    assert found["log_group"]["count"] == counts[risk.LOG]
    assert found["normal"]["count"] == counts[risk.NORMAL]


def test_an_expected_signal_is_normal_here_and_flagged_ones_follow_their_card():
    found = summarize([WIFI, GPS, RADAR_ODD, MYSTERY])
    assert [signal["level"] for signal in found["signals"]] == ["normal", "urgent", "soon", "log"]


# --- Rows are ordered by priority and identical signals grouped -------------------------------


def test_rows_follow_the_review_priority():
    found = summarize([DRONE_A, MYSTERY, GPS, BARRAGE], jamming=None)
    assert [row["review_id"] for row in found["rows"]["urgent"]] == [
        "possible_jamming",
        "gnss_band_signal",
        "unexpected_drone_link",
    ]
    ship = summarize([AIS_ODD, BEACON, DRONE_A, GPS], SHIP, fields={"region": "Baltic"})
    order = [row["review_id"] for level in ("urgent", "soon") for row in ship["rows"][level]]
    assert order == ["gnss_band_signal", "distress_beacon", "unexpected_drone_link", "ais_band_anomaly"]


def test_priority_order_matches_the_spec():
    assert risk.PRIORITY == (
        "possible_jamming",
        "gnss_band_signal",
        "distress_beacon",
        "unexpected_drone_link",
        "unauthorized_device",
        "ais_band_anomaly",
        "protected_band_activity",
        "restricted",
        "layers_disagree",
        "low_confidence",
        "unknown_signal",
    )


def test_identical_signals_are_grouped_into_one_row():
    found = summarize([DRONE_B, WIFI, DRONE_A])
    (row,) = found["rows"]["urgent"]
    assert row["title"] == "Possible drone links at 5.78 and 5.917 GHz"
    assert sorted(row["signals"]) == ["0", "2"]
    assert row["first_step"] == review.load_playbook()["by_id"]["unexpected_drone_link"]["do_now"][MILITARY][0]
    assert "5.78 and 5.917 GHz" in row["line"]


def test_one_signal_keeps_the_singular_title():
    (row,) = summarize([DRONE_A])["rows"]["urgent"]
    assert row["title"] == "Possible drone link at 5.78 GHz"


def test_a_jamming_assessment_and_the_signal_inside_it_are_one_row():
    found = summarize([{"center_frequency_hz": 915e6, "bandwidth_hz": 26e6}], jamming=JAMMING)
    (row,) = found["rows"]["urgent"]
    assert row["title"] == "Possible jamming across 902-928 MHz"
    assert row["card_signal"] == "jamming"


def test_frequencies_are_listed_plainly():
    assert risk.frequencies([5.92e9, 5.78e9]) == "5.78 and 5.92 GHz"
    assert risk.frequencies([433.9e6, 2.44e9]) == "433.9 MHz and 2.44 GHz"
    assert risk.frequencies([1e9, 2e9, 3e9]) == "1, 2 and 3 GHz"


def test_log_and_normal_are_one_line_each():
    found = summarize([WIFI, MYSTERY, {**MYSTERY, "center_frequency_hz": 5.96e9}])
    assert found["log_group"]["count"] == 2 and len(found["log_group"]["signals"]) == 2
    assert found["normal"]["kinds"] == [{"kind": "Wi-Fi & Bluetooth", "count": 1}]
    assert found["steps"] == {"detected": 3, "named": 1, "cards": 2}


# --- The scan log -------------------------------------------------------------------------


@pytest.mark.parametrize(("path", "jamming"), SCENES)
def test_the_log_is_chronological_from_start_to_summary(path, jamming):
    found = scene_summary(path, jamming)
    log = found["log"]
    assert log[0]["key"] == "log.start" and log[-1]["key"] == "log.done"
    order = [event["signal"] for event in log]
    assert order == sorted(order)
    assert log[-1]["vars"] == {
        "act": found["levels"][0]["count"],
        "soon": found["levels"][1]["count"],
        "log": found["levels"][2]["count"],
        "normal": found["levels"][3]["count"],
    }


def test_the_log_names_drones_gps_and_the_cautious_rule():
    rows = [GPS, {**DRONE_A, "remote_id": None, "signal_class": "drone_link", "class_confidence": 0.87}]
    keys = {event["key"]: event["vars"] for event in summarize(rows)["log"]}
    assert keys["log.gps"] == {"freq": "1.575 GHz"}
    assert keys["log.droneSure"] == {"freq": "5.78 GHz", "p": "87%"}
    assert keys["log.remoteId"] == {"freq": "5.78 GHz"}
    cautious = {event["key"] for event in summarize([BARRAGE])["log"]}
    assert "log.cautious" in cautious


def test_every_log_key_is_translated_in_all_three_languages():
    text = (ROOT / "frontend" / "lib" / "i18n.ts").read_text(encoding="utf-8")
    used = set()
    for path, jamming in SCENES:
        used |= {event["key"] for event in scene_summary(path, jamming)["log"]}
    used |= {"log.droneSure", "log.drone", "log.gps", "log.beacon", "log.notable", "log.jammingWide", "log.jammingSignal",
             "log.remoteId", "log.cautious", "log.unplaced.one", "log.unplaced.other", "log.bursts.one", "log.most"}
    for key in used:
        assert len(re.findall(rf'"{re.escape(key)}":', text)) == 3, key
