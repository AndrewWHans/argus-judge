import json

import pytest

from pipeline import lookup, uploads
from pipeline.inputs import InputError, combine_observations
from tests.test_sweep import rtl_power_lines

BANDS = lookup.load_bands()
SITE = lookup.load_site(lookup.DEFAULT_SITE)


def signal(mhz, width_khz, modulation="unknown", **extra):
    return {"center_frequency_hz": mhz * 1e6, "bandwidth_hz": width_khz * 1e3, "modulation": modulation, **extra}


# --- Recordings ----------------------------------------------------------------------------


def test_a_data_file_passes_through_unchanged():
    text = json.dumps([signal(2437, 20000, id=0)])
    assert uploads.recording_parts([("signals.json", text)]) == [("signals.json", text)]


def test_a_sweep_csv_becomes_signal_rows():
    text = rtl_power_lines(3, signals=[(91.4e6, 91.6e6, -30, None)])
    ((name, rows_text),) = uploads.recording_parts([("sweep.csv", text)])
    rows = json.loads(rows_text)
    assert name == "sweep.csv" and len(rows) == 1
    assert rows[0]["center_frequency_hz"] == pytest.approx(91.5e6, abs=1e5)
    assert rows[0]["id"] == "sweep.csv#0" and rows[0]["source"] == "sweep.csv"
    observations, total = combine_observations([(name, rows_text)])
    assert total == 1 and observations[0]["center_frequency_hz"] == rows[0]["center_frequency_hz"]


def test_a_quiet_sweep_or_a_broken_one_says_so():
    with pytest.raises(InputError, match="no signals stood out"):
        uploads.recording_parts([("quiet.csv", rtl_power_lines(3))])
    with pytest.raises(InputError) as broken:
        uploads.recording_parts([("broken.csv", "not, a, sweep\n")])
    assert broken.value.field == "data"


# --- Known emitters ------------------------------------------------------------------------


def test_emitters_from_json_with_ranges_or_a_centre():
    text = json.dumps(
        [
            {"name": "Gate radio", "low_mhz": 462.5, "high_mhz": 462.75},
            {"name": "Plant LoRa gateway", "frequency_mhz": 915, "width_khz": 500},
            {"name": "Beacon", "frequency_mhz": 433.92},
        ]
    )
    found = uploads.parse_emitters([("site.json", text)])
    assert [entry["name"] for entry in found] == ["Gate radio", "Plant LoRa gateway", "Beacon"]
    assert (found[1]["low_hz"], found[1]["high_hz"]) == (914.75e6, 915.25e6)
    assert found[2]["high_hz"] - found[2]["low_hz"] == pytest.approx(200e3)
    assert all(entry["source"] == "site.json" for entry in found)


def test_emitters_from_an_object_or_a_csv():
    wrapped = json.dumps({"emitters": [{"name": "Gate radio", "frequency_mhz": 462.6}]})
    assert uploads.parse_emitters([("a.json", wrapped)])[0]["name"] == "Gate radio"
    csv_text = "name,low_mhz,high_mhz,frequency_mhz\nGate radio,462.5,462.75,\nTower link,,,5800\n"
    found = uploads.parse_emitters([("emitters.csv", csv_text)])
    assert [entry["name"] for entry in found] == ["Gate radio", "Tower link"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[]", "lists no emitters"),
        ('[{"frequency_mhz": 915}]', "has no name"),
        ('[{"name": "X"}]', "needs low_mhz and high_mhz"),
        ('[{"name": "X", "low_mhz": 920, "high_mhz": 910}]', "does not make sense"),
        ('[{"name": "X", "frequency_mhz": "lots"}]', "must be a number"),
        ("{not json", "not valid JSON"),
        ('{"radios": []}', "expected a list"),
    ],
)
def test_a_bad_emitter_list_says_what_is_wrong(text, message):
    with pytest.raises(InputError, match=message) as error:
        uploads.parse_emitters([("list.json", text)])
    assert error.value.field == "emitters"


def test_an_emitter_csv_is_not_mistaken_for_a_sweep():
    csv_text = "name,frequency_mhz\nGate radio,462.6\n"
    assert not uploads._is_sweep("emitters.csv", csv_text)
    assert uploads._is_sweep("sweep.csv", rtl_power_lines(1))


# --- Known emitters in the site check --------------------------------------------------------

GATE = {"name": "Gate radio", "low_hz": 462.5e6, "high_hz": 462.75e6, "source": "list.json"}


def test_a_signal_matching_a_known_emitter_is_expected():
    result = lookup.check_all([signal(462.6, 12.5, "FM")], BANDS, SITE, emitters=[GATE])[0]
    assert (result["triage"], result["title"]) == ("expected", "Known at this site")
    assert "Gate radio" in result["reason"]
    assert result["kind"] == lookup.KNOWN
    without = lookup.check_all([signal(462.6, 12.5, "FM")], BANDS, SITE)[0]
    assert without["triage"] == "unknown"


def test_a_known_emitter_never_hides_gps_or_the_restricted_list():
    gps = {"name": "GPS repeater", "low_hz": 1570e6, "high_hz": 1580e6, "source": "list.json"}
    assert lookup.check_all([signal(1575.42, 2000)], BANDS, SITE, emitters=[gps])[0]["triage"] == "needs_review"
    restricted = {**SITE, "restricted": [{"name": "Quiet", "low_mhz": 462, "high_mhz": 463, "why": "Keep quiet."}]}
    assert lookup.check_all([signal(462.6, 12.5, "FM")], BANDS, restricted, emitters=[GATE])[0]["triage"] == "needs_review"


def test_a_known_emitter_in_a_listed_band_keeps_that_bands_kind():
    lora = {"name": "Plant LoRa gateway", "low_hz": 914.75e6, "high_hz": 915.25e6, "source": "list.json"}
    result = lookup.check_all([signal(915, 125, "LoRa")], BANDS, SITE, emitters=[lora])[0]
    assert result["title"] == "Known at this site" and result["kind"] == "Sensors & gadgets"
