import json

import pytest
from fastapi.testclient import TestClient

from pipeline import live_risk, risk, server


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def snapshot(*signals, wifi_frames=0, stop="2.4 GHz"):
    return {
        "listening": True,
        "source": "radio",
        "stops": [
            {"name": stop, "frequency_hz": 2440e6, "seen": [], "wifi": {"frames": wifi_frames}, "signals": list(signals)}
        ],
        "alerts": [],
    }


def heard(frequency_mhz, label, confidence=0.9, width_mhz=1.0, distance="", level_db=None):
    return {
        "frequency_hz": frequency_mhz * 1e6,
        "bandwidth_hz": width_mhz * 1e6,
        "snr_db": 20.0,
        "class": label,
        "confidence": confidence,
        "rule_class": "",
        "level_db": level_db,
        "distance": distance,
    }


BRIDGE = {"name": "Bridge laptop", "low_hz": 2400e6, "high_hz": 2401e6, "source": "list.json"}


def test_live_signals_become_a_risk_report():
    report, facts = live_risk.build(
        snapshot(heard(1575.42, "unknown", width_mhz=2), heard(98.7, "fm_broadcast", width_mhz=0.2)),
        live_risk.DeviceClock(Clock()),
        "commercial_ship",
    )
    levels = {entry["level"]: entry["count"] for entry in report["risk"]["levels"]}
    assert levels["urgent"] == 1
    assert report["risk"]["rows"]["urgent"][0]["review_id"] == "gnss_band_signal"
    assert set(facts) == {"2.4 GHz:1575.4:unknown", "2.4 GHz:98.7:fm_broadcast"}


def test_noise_is_not_reported_and_nothing_heard_is_no_report():
    report, facts = live_risk.build(snapshot(heard(2440, "noise")), live_risk.DeviceClock(Clock()))
    assert report is None and facts == {}


def test_distance_reaches_the_rows():
    report, _ = live_risk.build(
        snapshot(heard(2426, "bluetooth", distance="~8 m", level_db=-60), heard(2480, "bluetooth", distance="~3 m", level_db=-50)),
        live_risk.DeviceClock(Clock()),
        "commercial_ship",
        emitters=[BRIDGE],
    )
    (row,) = report["risk"]["rows"]["soon"]
    assert row["review_id"] == "unauthorized_device"
    assert row["distance"] == "About 3 m"  # the strongest is the closest


def test_a_device_that_stays_ten_minutes_becomes_act_now():
    clock = Clock()
    devices = live_risk.DeviceClock(clock)
    seen = snapshot(heard(2426, "bluetooth"))
    first, _ = live_risk.build(seen, devices, "commercial_ship", emitters=[BRIDGE])
    assert first["risk"]["rows"]["soon"]
    for clock.now in range(30, 631, 30):  # one pass every 30 s, heard every time
        later, _ = live_risk.build(seen, devices, "commercial_ship", emitters=[BRIDGE])
    assert [row["review_id"] for row in later["risk"]["rows"]["urgent"]] == ["unauthorized_device"]


def test_a_device_gone_a_while_starts_afresh():
    clock = Clock()
    devices = live_risk.DeviceClock(clock)
    assert devices.seen_for("bluetooth", 2426e6) == 0
    clock.now = 100
    assert devices.seen_for("bluetooth", 2426.3e6) == 100  # same device, within 1 MHz
    clock.now = 100 + live_risk.FORGET_AFTER_S + 1
    assert devices.seen_for("bluetooth", 2426e6) == 0


def test_wifi_needs_confirmed_frames_live():
    wifi = heard(2437, "wifi", width_mhz=20)
    without, _ = live_risk.build(snapshot(wifi), live_risk.DeviceClock(Clock()), "commercial_ship", emitters=[BRIDGE])
    framed, _ = live_risk.build(
        snapshot(wifi, wifi_frames=14), live_risk.DeviceClock(Clock()), "commercial_ship", emitters=[BRIDGE]
    )
    assert not without["risk"]["rows"]["soon"]
    assert [row["review_id"] for row in framed["risk"]["rows"]["soon"]] == ["unauthorized_device"]


def test_the_chat_hears_the_risk_summary_with_rough_distance_only():
    report, _ = live_risk.build(
        snapshot(heard(2426, "bluetooth", distance="~8 m", level_db=-60)),
        live_risk.DeviceClock(Clock()),
        "commercial_ship",
        emitters=[BRIDGE],
    )
    text = risk.context_lines(report["risk"])
    assert "0 act now, 1 check soon" in text
    assert "About 8 m, rough, from signal strength; no direction" in text


# --- The service -------------------------------------------------------------------------


@pytest.fixture
def live_client(monkeypatch):
    monkeypatch.setattr(server, "_active", None)
    monkeypatch.setattr(server, "_signals", {})
    monkeypatch.setitem(server._live_role, "profile", None)
    monkeypatch.setitem(server._live_role, "emitters", [])
    return TestClient(server.app)


def test_a_live_update_feeds_the_overview_the_cards_and_the_chat(live_client, monkeypatch):
    monkeypatch.setattr(server._live, "snapshot", lambda: {**snapshot(heard(2426, "bluetooth")), "listening": True})
    emitters = [{"name": "list.json", "text": json.dumps([{"name": "Bridge laptop", "low_mhz": 2400, "high_mhz": 2401}])}]
    res = live_client.post("/live/role", json={"profile": "commercial_ship", "emitters": emitters})
    assert res.status_code == 200
    report = res.json()["report"]
    assert report["risk"]["rows"]["soon"][0]["title"].startswith("Not on the ship's list")
    card = live_client.post(
        "/review", json={"signal_id": "2.4 GHz:2426.0:bluetooth", "profile": {"id": "commercial_ship"}}
    ).json()
    assert card["card"]["review_id"] == "unauthorized_device"
    assert card["polish_available"] is False
    assert "Risk summary" in live_client.get("/context").json()["context"]


def test_a_bad_live_role_is_refused(live_client):
    assert live_client.post("/live/role", json={"profile": "pirate"}).status_code == 400
    bad = [{"name": "list.json", "text": "[]"}]
    res = live_client.post("/live/role", json={"profile": "commercial_ship", "emitters": bad})
    assert (res.status_code, res.json()["field"]) == (400, "emitters")


@pytest.mark.parametrize(("value", "expected"), [("", False), ("0", False), ("1", True), ("on", True), ("TRUE", True)])
def test_polish_is_off_unless_asked_for(monkeypatch, value, expected):
    monkeypatch.setenv("ARGUS_POLISH", value)
    assert server._polish_enabled() is expected
