import json
from pathlib import Path

import pytest

from context_sources import osm_site, rtl433
from pipeline import lookup
from pipeline.context import build_context, build_summary

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "data" / "observations-site-demo.jsonl"
BANDS = lookup.load_bands()
SITE = lookup.load_site(lookup.DEFAULT_SITE)


def signal(mhz, width_khz, modulation="unknown", **extra):
    return {"center_frequency_hz": mhz * 1e6, "bandwidth_hz": width_khz * 1e3, "modulation": modulation, **extra}


def triage(observation, site=SITE):
    return lookup.check(observation, BANDS, site)


def test_every_demo_signal_lands_in_its_expected_group():
    rows = [json.loads(line) for line in DEMO.read_text().splitlines() if line.strip()]
    misses = [
        (row["id"], row["expected_triage"], result["triage"])
        for row, result in zip(rows, lookup.check_all(rows, BANDS, SITE))
        if row["expected_triage"] != result["triage"]
    ]
    assert misses == []


def test_band_table_is_well_formed():
    ids = [band["id"] for band in BANDS]
    assert len(ids) == len(set(ids))
    for band in BANDS:
        assert band["low_hz"] < band["high_hz"], band["id"]
        assert band["width_min_hz"] <= band["width_max_hz"], band["id"]
        assert band["hops"] in ("yes", "no", "either"), band["id"]
        assert band["flag"] in ("none", "protected", "alert_any_signal"), band["id"]
        assert "{" not in band["check_next"], band["id"]


def test_site_files_only_name_bands_that_exist():
    ids = {band["id"] for band in BANDS}
    for path in (ROOT / "data" / "context").glob("site*.json"):
        site = json.loads(path.read_text())
        assert set(site["expected_bands"]) <= ids, path.name
        for feature in site.get("nearby", []):
            assert set(feature["implies"]) <= ids, path.name


def test_any_signal_on_gps_l1_needs_a_closer_look():
    result = triage(signal(1575.42, 2000))
    assert result["triage"] == lookup.REVIEW
    assert result["protected"]


def test_drone_link_without_remote_id_needs_a_closer_look():
    assert triage(signal(2440, 2000, "FHSS", hopping=True, remote_id=False))["triage"] == lookup.REVIEW


def test_drone_link_with_remote_id_is_identified_not_flagged():
    result = triage(signal(2440, 2000, "FHSS", hopping=True, remote_id=True))
    assert result["triage"] == lookup.UNKNOWN
    assert "Remote ID" in result["check_next"]


def test_frequency_outside_the_table_is_unknown():
    assert triage(signal(3100, 1000))["triage"] == lookup.UNKNOWN


def test_narrowest_band_wins():
    assert triage(signal(1090, 2000, "PPM"))["matches"][0] == "adsb_1090"


def test_swapping_the_site_changes_what_is_expected():
    overseas = lookup.load_site(ROOT / "data" / "context" / "site_example_overseas.json")
    european = signal(868.3, 100, "FSK")
    assert triage(european)["triage"] == lookup.UNKNOWN
    assert triage(european, overseas)["triage"] == lookup.EXPECTED
    assert triage(signal(433.92, 50, "OOK"), overseas)["triage"] == lookup.REVIEW


def test_missing_site_file_names_the_setting(monkeypatch):
    monkeypatch.setenv("ARGUS_SITE", "data/context/nowhere.json")
    with pytest.raises(FileNotFoundError, match="ARGUS_SITE"):
        lookup.load_site()


def test_context_lists_flagged_signals_with_reasons():
    observations = [signal(2437, 20000, "OFDM", id=0), signal(1575.42, 2000, id=1)]
    rows = [
        {"id": index, "state": f"state {index}.", "answers": {"mode": ("other", 0.9)}, "lookup": result}
        for index, result in enumerate(lookup.check_all(observations, BANDS, SITE))
    ]
    questions = {"mode": {"type": "choice", "instructions": "Which?", "criteria": {"other": "x", "psk": "y"}}}
    names = {"knowledge": "k.json", "data": "d.jsonl"}
    context = build_context(names, questions, rows, total=2)
    assert "- needs a closer look (1): 1" in context
    assert "- expected here (1): 0" in context
    assert "Protected safety band" in context
    summary = build_summary(names, questions, rows, total=2, seconds=1.0)
    assert summary["site_check"] == {"needs_review": 1, "unknown": 0, "expected": 1}


def test_context_without_site_check_is_unchanged():
    rows = [{"id": 0, "state": "s.", "answers": {"mode": ("other", 0.9)}}]
    questions = {"mode": {"type": "choice", "instructions": "Which?", "criteria": {"other": "x", "psk": "y"}}}
    context = build_context({"knowledge": "k", "data": "d"}, questions, rows, total=1)
    assert "Site check" not in context


def test_rtl433_list_is_parsed_and_grouped():
    text = "intro\n\t= Supported device protocols =\n    [01]  Acme Weather Station\n    [02]* Nissan TPMS\nAfter\n"
    rows = rtl433.parse(text)
    assert [(row["rtl433_id"], row["category"], row["on_by_default"]) for row in rows] == [
        (1, "weather station", "yes"),
        (2, "tire pressure sensor", "no"),
    ]


def test_osm_reply_becomes_nearby_features():
    payload = {
        "elements": [
            {"type": "node", "id": 1, "lat": 41.7087, "lon": -86.3173,
             "tags": {"aeroway": "aerodrome", "name": "South Bend International Airport", "iata": "SBN"}},
            {"type": "way", "id": 2, "center": {"lat": 41.70, "lon": -86.24},
             "tags": {"power": "substation"}},
            {"type": "node", "id": 3, "lat": 41.71, "lon": -86.25, "tags": {"amenity": "cafe"}},
        ]
    }
    nearby = osm_site.features(payload, 41.703, -86.239)
    assert [item["kind"] for item in nearby] == ["power substation", "airport"]
    assert nearby[1]["name"] == "South Bend International Airport (SBN)"
    assert 6 < nearby[1]["distance_km"] < 7
    assert "adsb_1090" in nearby[1]["implies"]


def test_low_duty_cycle_with_a_pulse_interval_reads_as_pulsed_radar():
    radar = signal(3600, 1000, duty_cycle=0.0007, pulse_interval_s=0.001)
    assert triage(radar)["matches"][0] == "navy_radar_35"
    assert triage(radar)["protected"]
    steady = signal(3600, 20000, "OFDM", duty_cycle=0.5)
    assert triage(steady)["matches"][0] == "cbrs"


def _report(observations, site=SITE):
    from pipeline.context import build_site_report

    rows = [
        {"id": index, "state": "s.", "answers": {"mode": ("other", 0.9)}, "lookup": result}
        for index, result in enumerate(lookup.check_all(observations, BANDS, site))
    ]
    return build_site_report(rows)


def test_report_says_normal_when_everything_is_expected():
    report = _report([signal(2437, 20000, "OFDM", hopping=False), signal(98.7, 200, "FM")])
    assert report["verdict"] == "normal"
    assert report["headline"] == "Normal activity"
    assert report["flagged"] == []
    assert {entry["kind"] for entry in report["kinds"]} == {"Wi-Fi & Bluetooth", "Radio stations"}


def test_report_leads_with_what_needs_a_closer_look():
    report = _report([signal(98.7, 200, "FM"), signal(3100, 1000), signal(1575.42, 2000)])
    assert report["verdict"] == "review"
    assert report["headline"] == "1 signal needs a closer look"
    assert [item["title"] for item in report["flagged"]][0] == "Something on GPS"
    assert report["kinds"][0] == {"kind": "GPS", "count": 1, "worst": "needs_review"}
    assert report["questions"][0].startswith("Is the signal on GPS dangerous")


def test_report_without_site_check_is_none():
    from pipeline.context import build_site_report

    assert build_site_report([{"id": 0, "state": "s.", "answers": {}}]) is None


def test_report_carries_every_signal_worst_first_for_the_category_buttons():
    report = _report([signal(98.7, 200, "FM"), signal(1575.42, 2000), signal(3100, 1000)])
    assert [item["group"] for item in report["signals"]] == ["needs_review", "unknown", "expected"]
    assert {item["kind"] for item in report["signals"]} == {entry["kind"] for entry in report["kinds"]}


def test_provenance_names_the_site_and_changes_when_a_file_is_edited(tmp_path):
    site_file = tmp_path / "site.json"
    site_file.write_text(json.dumps({"name": "Test field", "latitude": 1.5, "longitude": -2.5}), encoding="utf-8")
    first = lookup.provenance(site_file)
    assert first["site"] == {"name": "Test field", "latitude": 1.5, "longitude": -2.5}
    assert first["versions"]["site_profile"].startswith("site.json sha256:")
    assert first["versions"]["band_table"] == lookup.provenance()["versions"]["band_table"]

    site_file.write_text(json.dumps({"name": "Test field", "latitude": 1.6, "longitude": -2.5}), encoding="utf-8")
    assert lookup.provenance(site_file)["versions"]["site_profile"] != first["versions"]["site_profile"]


def test_andrews_detections_become_rows_crediting_him():
    from context_sources import scenarios

    detection = {"detection_id": "d3", "center_freq_hz": 2.4425e9, "bandwidth_hz": 8e6, "duty_cycle": 0.12}
    hopping = scenarios.detection_row({**detection, "burst_pattern": "hopping"}, "scenario_drone.json")
    assert hopping == {
        "id": "d3",
        "center_frequency_hz": 2.4425e9,
        "bandwidth_hz": 8e6,
        "modulation": "unknown",
        "hopping": True,
        "duty_cycle": 0.12,
        "note": "From Andrew's scenario_drone.json, detection d3; illustrative, not a real capture.",
    }
    assert scenarios.detection_row({**detection, "burst_pattern": "continuous"}, "x")["hopping"] is False
    assert "hopping" not in scenarios.detection_row({**detection, "burst_pattern": "bursty"}, "x")


def test_converted_scenes_match_andrews_files():
    # data/scenes/ must be what the converter makes from data/contract/; rerun it after editing his files.
    from context_sources import scenarios

    for name in scenarios.NAMES:
        source = json.loads((scenarios.SOURCE / f"scenario_{name}.json").read_text(encoding="utf-8"))
        rows, jamming = scenarios.convert(source, f"scenario_{name}.json")
        saved = (scenarios.SCENES / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()
        assert [json.loads(line) for line in saved] == rows
        assessment = scenarios.SCENES / f"{name}-assessment.json"
        assert (json.loads(assessment.read_text(encoding="utf-8")) if assessment.exists() else None) == jamming


# --- User profiles ---------------------------------------------------------------------


MARITIME = lookup.load_bands(lookup.PROFILE_BANDS["commercial_ship"])


def test_the_maritime_table_is_consistent():
    profiles = lookup.load_profiles()
    ids = {band["id"] for band in MARITIME}
    assert ids.isdisjoint({band["id"] for band in BANDS})
    assert set(profiles["profiles"]["commercial_ship"]["extra_expected_bands"]) <= ids
    for band in MARITIME:
        assert band["low_hz"] < band["high_hz"] and band["width_min_hz"] <= band["width_max_hz"]
        assert band["id"] in lookup.KIND_BY_BAND


def test_no_profile_leaves_the_site_check_as_it_was():
    bands, site = lookup.for_profile(None, BANDS, SITE)
    assert bands == BANDS and site == SITE
    bands, site = lookup.for_profile("military_site_survey", BANDS, SITE)
    assert bands == BANDS and site["expected_bands"] == SITE["expected_bands"]


def test_a_ship_loads_the_maritime_bands_and_expects_them():
    bands, site = lookup.for_profile("commercial_ship", BANDS, SITE)
    assert len(bands) == len(BANDS) + len(MARITIME)
    extra = lookup.load_profiles()["profiles"]["commercial_ship"]["extra_expected_bands"]
    assert site["expected_bands"] == SITE["expected_bands"] + extra
    assert SITE["expected_bands"] == lookup.load_site(lookup.DEFAULT_SITE)["expected_bands"]  # not changed in place


def test_marine_radio_is_expected_on_a_ship_and_not_on_land():
    vhf = signal(156.8, 16, "FM", hopping=False)
    assert lookup.check_all([vhf], BANDS, SITE)[0]["triage"] == "unknown"
    on_ship = lookup.check_all([vhf], BANDS, SITE, profile="commercial_ship")[0]
    assert on_ship["triage"] == "expected"
    assert on_ship["kind"] == "Ships & boats"


def test_a_distress_beacon_needs_a_closer_look_under_its_own_title():
    result = lookup.check_all([signal(406.05, 3)], BANDS, SITE, profile="commercial_ship")[0]
    assert (result["triage"], result["title"], result["kind"]) == (
        "needs_review",
        "Possible distress beacon",
        "Distress beacons",
    )


def test_an_unknown_profile_is_refused():
    with pytest.raises(KeyError):
        lookup.for_profile("pirate", BANDS, SITE)



# --- Sign-in answers pick the site ------------------------------------------------------


PROFILES = lookup.load_profiles()["profiles"]


def options(profile, field):
    return next(entry["options"] for entry in PROFILES[profile]["setup_fields"] if entry["id"] == field)


@pytest.mark.parametrize("site_type", options("military_site_survey", "site_type"))
def test_each_site_type_picks_a_site_profile(site_type):
    files = lookup.site_files("military_site_survey", {"site_type": site_type, "region": "United States"})
    expected = "site_power_plant.json" if site_type.startswith("Critical infrastructure") else "site.json"
    assert [path.name for path in files] == [expected]


def test_the_site_type_mapping_names_real_options():
    assert set(lookup.SITE_TYPE_FILES) <= set(options("military_site_survey", "site_type"))


@pytest.mark.parametrize(
    ("profile", "region"),
    [("military_site_survey", region) for region in options("military_site_survey", "region")]
    + [("commercial_ship", region) for region in options("commercial_ship", "region")],
)
def test_each_region_picks_a_frequency_list(profile, region):
    files = [path.name for path in lookup.site_files(profile, {"region": region})]
    if region in ("United States", "US waters"):
        assert files == ["site.json"]
    else:
        assert files == ["site.json", "site_example_overseas.json"]
        site = lookup.site_for(profile, {"region": region})
        assert site["frequency_list"].startswith("Example only")
        assert "latitude" not in site and site["name"].endswith(region)


def test_the_us_region_names_are_real_options():
    regions = set(options("military_site_survey", "region")) | set(options("commercial_ship", "region"))
    assert lookup.US_REGIONS <= regions


def test_site_type_only_applies_to_the_military_profile():
    files = lookup.site_files("commercial_ship", {"site_type": "Critical infrastructure (power, water, comms)"})
    assert [path.name for path in files] == ["site.json"]


def test_no_answers_keep_the_demo_site():
    assert lookup.site_for() == lookup.load_site()
    assert lookup.site_for("military_site_survey", {}) == lookup.load_site()


def test_a_power_plant_does_not_expect_wifi_24_but_a_base_does():
    wifi = signal(2437, 20000, "OFDM", hopping=False)
    plant = {"site_type": "Critical infrastructure (power, water, comms)", "region": "United States"}
    base = {"site_type": "Base perimeter", "region": "United States"}
    assert lookup.check_all([wifi], profile="military_site_survey", fields=plant)[0]["triage"] == "unknown"
    assert lookup.check_all([wifi], profile="military_site_survey", fields=base)[0]["triage"] == "expected"


def test_overseas_lists_keep_868_and_what_the_site_type_uses():
    plant = lookup.site_for(
        "military_site_survey", {"site_type": "Critical infrastructure (power, water, comms)", "region": "Europe"}
    )
    assert "srd_868" in plant["expected_bands"]
    assert "wifi_24" not in plant["expected_bands"]  # in the overseas list, but a power plant does not use it
    assert plant["restricted"]  # the overseas list's restricted channel


def test_868_mhz_is_expected_in_europe_and_not_in_the_us():
    lora = signal(868.3, 125, "LoRa")
    europe = lookup.check_all([lora], profile="military_site_survey", fields={"region": "Europe"})[0]
    us = lookup.check_all([lora], profile="military_site_survey", fields={"region": "United States"})[0]
    assert europe["triage"] == "expected"
    assert us["triage"] != "expected"


def test_a_ship_abroad_still_expects_marine_bands():
    site = lookup.for_profile("commercial_ship", fields={"region": "Baltic"})[1]
    assert {"marine_vhf", "ais", "srd_868"} <= set(site["expected_bands"])


def test_provenance_names_every_site_file_used():
    found = lookup.provenance(profile="military_site_survey", fields={"region": "Europe"})
    assert found["versions"]["site_profile"].startswith("site.json sha256:")
    assert " + site_example_overseas.json sha256:" in found["versions"]["site_profile"]


def test_every_setup_field_says_what_it_changes():
    for profile in PROFILES.values():
        for field in profile["setup_fields"]:
            assert field.get("hint"), field["id"]

def test_check_says_where_the_signal_was_heard_and_its_band():
    wifi = triage(signal(2437, 20000, "OFDM", hopping=False))
    assert wifi["frequency_hz"] == 2437e6
    assert wifi["band"] == "Wi-Fi 2.4 GHz"
    lost = triage(signal(50, 10))
    assert lost["frequency_hz"] == 50e6
    assert lost["band"] is None


def test_report_signals_carry_frequency_and_band_for_the_data_page():
    report = _report([signal(98.7, 200, "FM")])
    assert report["signals"][0]["frequency_hz"] == 98.7e6
    assert report["signals"][0]["band"] == "FM radio broadcast"


def test_bands_to_watch_puts_the_most_urgent_first():
    site = {**SITE, "restricted": [{"name": "Test range", "low_mhz": 400, "high_mhz": 410, "why": "Range in use."}]}
    watch = lookup.bands_to_watch(BANDS, site)
    priorities = [entry["priority"] for entry in watch]
    assert priorities == sorted(priorities, key=lookup.WATCH_PRIORITY.index)
    assert watch[0] == {
        "id": "Test range",
        "name": "Test range",
        "low_hz": 400e6,
        "high_hz": 410e6,
        "priority": "restricted",
        "why": "Range in use.",
    }
    by_id = {entry["id"]: entry for entry in watch}
    assert by_id["gnss_l1"]["priority"] == "any_signal"
    assert by_id["drone_video_58"]["priority"] == "drone"
    assert by_id["adsb_1090"]["priority"] == "safety"
    assert all(entry["why"] for entry in watch)
    # Ordinary bands are left out, and so are safety bands this site does not normally hear.
    assert "wifi_24" not in by_id
    assert "weather_radar_c" not in by_id
