import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pipeline import analysis, lookup, server
from pipeline import review as review_module
from pipeline import trace as trace_module
from pipeline.inputs import InputError

ROOT = Path(__file__).resolve().parents[1]

QUESTIONS = {
    "mode": {
        "type": "choice",
        "instructions": "Which signal type is this most likely?",
        "criteria": {"morse": "Morse code; OOK", "other": "any other signal"},
    }
}
ROWS = [
    {"id": 0, "center_frequency_hz": 7030000, "bandwidth_hz": 100, "modulation": "OOK"},
    {"id": 1, "center_frequency_hz": 14230000, "bandwidth_hz": 2700, "modulation": "FM"},
]


def fake_run(questions, observations, profile=None, fields=None, emitters=None):
    # Row 0 gets the first answer (Morse), every other row gets "other".
    first = next(iter(questions["mode"]["criteria"]))
    return [
        {
            "id": observation["id"],
            "state": f"state of {observation['id']}.",
            "answers": {"mode": (first if observation["id"] == 0 else "other", 0.9)},
        }
        for observation in observations
    ]


def body(knowledge=None, data=None):
    return {
        "knowledge": {
            "name": "questions.json",
            "text": json.dumps(QUESTIONS) if knowledge is None else knowledge,
        },
        "data": {
            "name": "observations.json",
            "text": json.dumps(ROWS) if data is None else data,
        },
    }


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(analysis, "run", fake_run)
    monkeypatch.setattr(server, "_active", None)
    monkeypatch.setattr(server, "_source", None)
    monkeypatch.setattr(server, "_signals", {})
    return TestClient(server.app)


def many_rows(count):
    return json.dumps([{**ROWS[0], "id": index} for index in range(count)])


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_no_context_before_a_run(client):
    assert client.get("/context").json() == {"active": False, "running": False}


def test_classify_returns_a_summary_and_activates_the_context(client):
    response = client.post("/classify", json=body())
    assert response.status_code == 200
    summary = response.json()["summary"]
    assert summary["observations"] == 2
    assert summary["questions"][0]["counts"] == {"morse": 1, "other": 1}

    context = client.get("/context").json()
    assert context["active"] is True
    assert context["summary"] == summary
    assert "- morse (1): 0" in context["context"]


def test_classify_accepts_several_files(client):
    questions = json.loads((ROOT / "data" / "data-full.json").read_text())
    response = client.post(
        "/classify",
        json={
            "knowledge": [
                {"name": "data_1.json", "text": (ROOT / "data" / "data_1.json").read_text()},
                {"name": "data_2.json", "text": (ROOT / "data" / "data_2.json").read_text()},
            ],
            "data": [
                {"name": "a.json", "text": json.dumps([ROWS[0]])},
                {"name": "b.json", "text": json.dumps([ROWS[1]])},
            ],
        },
    )
    assert response.status_code == 200
    summary = response.json()["summary"]
    assert summary["knowledge_name"] == "data_1.json, data_2.json"
    assert summary["data_name"] == "a.json, b.json"
    assert summary["observations"] == 2
    assert summary["questions"][0]["counts"] == {
        option: 1 if option in ("enemy", "other") else 0
        for option in questions["mode"]["criteria"]
    }


def test_criteria_only_knowledge_is_a_400(client):
    response = client.post(
        "/classify",
        json=body(knowledge=(ROOT / "data" / "data_2.json").read_text()),
    )
    assert response.status_code == 400
    assert response.json()["field"] == "knowledge"
    assert "instructions" in response.json()["error"]


def test_clearing_the_context(client):
    client.post("/classify", json=body())
    assert client.delete("/context").json() == {"active": False, "running": False}
    assert client.get("/context").json()["active"] is False
    refused = client.post("/reclassify", json={"count": 1})
    assert refused.status_code == 400
    assert "Scan first" in refused.json()["error"]


def test_reclassify_remaining_replaces_the_window(client):
    first = client.post("/classify", json=body(data=many_rows(105)))
    assert first.status_code == 200
    assert first.json()["summary"]["observations"] == 100
    assert first.json()["summary"]["row_offset"] == 0

    response = client.post("/reclassify", json={"remaining": True})
    assert response.status_code == 200
    summary = response.json()["summary"]
    assert summary["observations"] == 5
    assert summary["row_offset"] == 100
    context = client.get("/context").json()
    assert context["summary"] == summary
    assert "rows 101\u2013105 of 105" in context["context"]
    assert "Rows 1\u2013100 are not part of this result." in context["context"]


def test_reclassify_count_starts_from_the_first_row(client):
    client.post("/classify", json=body(data=many_rows(10)))
    response = client.post("/reclassify", json={"count": 3})
    assert response.status_code == 200
    summary = response.json()["summary"]
    assert summary["observations"] == 3
    assert summary["row_offset"] == 0
    assert "first 3 of 10" in client.get("/context").json()["context"]
    assert "7 rows have not been classified." in client.get("/context").json()["context"]


def test_reclassify_remaining_count_is_the_next_batch(client):
    client.post("/classify", json=body(data=many_rows(105)))
    response = client.post("/reclassify", json={"remaining": True, "count": 3})
    summary = response.json()["summary"]
    assert summary["row_offset"] == 100
    assert summary["observations"] == 3


def test_reclassify_clamps_a_count_past_the_end(client):
    client.post("/classify", json=body())
    response = client.post("/reclassify", json={"count": 50})
    assert response.status_code == 200
    assert response.json()["summary"]["observations"] == 2


def test_reclassify_without_a_run_is_a_400(client):
    response = client.post("/reclassify", json={"remaining": True})
    assert response.status_code == 400
    assert "Scan first" in response.json()["error"]


def test_reclassify_remaining_when_nothing_is_left_is_a_400(client):
    client.post("/classify", json=body())
    response = client.post("/reclassify", json={"remaining": True})
    assert response.status_code == 400
    assert "already been classified" in response.json()["error"]
    assert client.get("/context").json()["summary"]["observations"] == 2


def test_reclassify_rejects_a_non_positive_count(client):
    client.post("/classify", json=body())
    response = client.post("/reclassify", json={"count": 0})
    assert response.status_code == 400
    assert "at least 1" in response.json()["error"]


def test_reclassify_while_one_is_going_is_a_409(client):
    client.post("/classify", json=body(data=many_rows(105)))
    assert server._lock.acquire(blocking=False)
    try:
        response = client.post("/reclassify", json={"remaining": True})
        assert response.status_code == 409
        assert client.get("/context").json()["running"] is True
    finally:
        server._lock.release()


def test_malformed_knowledge_is_a_400_on_that_field(client):
    response = client.post("/classify", json=body(knowledge="{nope"))
    assert response.status_code == 400
    assert response.json()["field"] == "knowledge"
    assert "line 1" in response.json()["error"]


def test_bad_data_is_a_400_on_that_field(client):
    response = client.post("/classify", json=body(data=json.dumps([{"id": 1}])))
    assert response.status_code == 400
    assert response.json()["field"] == "data"
    assert "Row 1" in response.json()["error"]


def test_missing_file_is_a_400(client):
    response = client.post("/classify", json={"knowledge": body()["knowledge"]})
    assert response.status_code == 400
    assert "error" in response.json()


def test_a_failed_run_keeps_the_previous_context(client, monkeypatch):
    client.post("/classify", json=body())
    monkeypatch.setattr(analysis, "run", lambda *_: (_ for _ in ()).throw(RuntimeError("out of memory")))
    response = client.post("/classify", json=body())
    assert response.status_code == 500
    assert "out of memory" in response.json()["error"]
    assert client.get("/context").json()["active"] is True


def test_ollama_down_is_a_502(client, monkeypatch):
    def unreachable(*_):
        raise analysis.OllamaError("Ollama is not reachable at http://127.0.0.1:11434: refused")

    monkeypatch.setattr(analysis, "run", unreachable)
    response = client.post("/classify", json=body())
    assert response.status_code == 502
    assert "Ollama is not reachable" in response.json()["error"]


def test_a_question_laya_cannot_fit_is_a_400_on_knowledge(client, monkeypatch):
    def too_long(*_):
        raise InputError("knowledge", "Question 'mode' does not fit in HEAD_MAX_LEN=448.")

    monkeypatch.setattr(analysis, "run", too_long)
    response = client.post("/classify", json=body())
    assert response.status_code == 400
    assert response.json()["field"] == "knowledge"


def test_a_second_run_while_one_is_going_is_a_409(client):
    assert server._lock.acquire(blocking=False)
    try:
        response = client.post("/classify", json=body())
        assert response.status_code == 409
        assert client.get("/context").json()["running"] is True
    finally:
        server._lock.release()


def test_scene_lists_the_demo_signals_without_running_laya(client):
    res = client.get("/scene")
    assert res.status_code == 200
    scene = res.json()
    assert scene["title"] == "Notre Dame campus"
    assert "not a live radio" in scene["badge"]
    assert len(scene["signals"]) == scene["total"] > 0
    assert client.get("/context").json()["active"] is False


def test_scan_runs_the_built_in_scene_and_labels_it_as_a_demo(client):
    res = client.post("/scan", json={})
    assert res.status_code == 200
    summary = res.json()["summary"]
    assert summary["scene"]["badge"].startswith("Demo mode")
    assert client.get("/context").json()["summary"]["scene"] == summary["scene"]


def test_unknown_scene_is_refused(client):
    assert client.post("/scan", json={"scene": "moon"}).status_code == 404
    assert client.get("/scene", params={"name": "moon"}).status_code == 404


def test_scene_signals_carry_their_site_check(client):
    signals = client.get("/scene").json()["signals"]
    for signal in signals:
        assert signal["triage"] in lookup.GROUPS
        assert signal["kind"] and signal["title"]
    # The demo file says which group each signal should land in; /scene must agree.
    rows = [
        json.loads(line)
        for line in (ROOT / "data" / "observations-site-demo.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    wanted = {str(row["id"]): row["expected_triage"] for row in rows}
    assert {signal["id"]: signal["triage"] for signal in signals} == wanted
    by_title = {signal["title"] for signal in signals}
    assert {"Something on GPS", "Possible drone", "Normal here"} <= by_title


def test_scene_gives_the_sensor_location_from_the_site_profile(client):
    location = client.get("/scene").json()["location"]
    assert location == {
        "name": "Notre Dame campus (demo site)",
        "latitude": 41.703,
        "longitude": -86.239,
        "source": "site_profile",
    }


def test_scene_location_is_null_when_the_site_profile_cannot_be_read(client, monkeypatch):
    monkeypatch.setenv("ARGUS_SITE", "data/context/no-such-site.json")
    res = client.get("/scene")
    assert res.status_code == 200
    assert res.json()["location"] is None


def test_a_result_says_which_site_and_files_it_used(client):
    summary = client.post("/scan", json={}).json()["summary"]
    found = summary["provenance"]
    assert found["site"]["name"].startswith("Notre Dame")
    assert isinstance(found["site"]["latitude"], float) and isinstance(found["site"]["longitude"], float)
    assert found["versions"]["band_table"].startswith("bands.csv sha256:")
    assert found["versions"]["site_profile"].startswith("site.json sha256:")
    assert found["versions"]["model"]
    assert client.get("/context").json()["summary"]["provenance"] == found


def test_a_result_stands_when_the_site_profile_cannot_be_read(client, monkeypatch):
    monkeypatch.setenv("ARGUS_SITE", "data/context/no-such-site.json")
    res = client.post("/scan", json={})
    assert res.status_code == 200
    assert res.json()["summary"]["provenance"] is None


def test_scene_still_plays_when_the_site_check_cannot_load(client, monkeypatch):
    def broken(*_args, **_kwargs):
        raise FileNotFoundError("no site file")

    monkeypatch.setattr(server, "check_all", broken)
    res = client.get("/scene")
    assert res.status_code == 200
    signals = res.json()["signals"]
    assert signals and all("triage" not in signal for signal in signals)


def fake_run_with_site_check(questions, observations, profile=None, fields=None, emitters=None):
    # Laya is faked; the site check is the real one, since it decides the verdict.
    return [
        {**row, "lookup": result, **analysis.classifier_fields(observation)}
        for row, result, observation in zip(
            fake_run(questions, observations),
            lookup.check_all(observations, profile=profile, fields=fields, emitters=emitters),
            observations,
        )
    ]


@pytest.fixture
def scene_client(client, monkeypatch):
    monkeypatch.setattr(analysis, "run", fake_run_with_site_check)
    return client


ANDREW = "Demo: illustrative scenario by Andrew, not a real capture"


def test_normal_day_is_normal_activity(scene_client):
    summary = scene_client.post("/scan", json={"scene": "normal"}).json()["summary"]
    report = summary["site_report"]
    assert (report["verdict"], report["headline"]) == ("normal", "Normal activity")
    assert report["counts"] == {"needs_review": 0, "unknown": 0, "expected": 2}
    assert "jamming" not in report
    assert summary["scene"] == {"name": "normal", "title": "Notre Dame campus", "badge": ANDREW}


def test_drone_nearby_has_one_signal_needing_a_closer_look(scene_client):
    report = scene_client.post("/scan", json={"scene": "drone"}).json()["summary"]["site_report"]
    assert (report["verdict"], report["headline"]) == ("review", "1 signal needs a closer look")
    assert report["counts"]["needs_review"] == 1
    flagged = [item for item in report["signals"] if item["group"] == "needs_review"]
    assert [(item["id"], item["kind"]) for item in flagged] == [("d3", "Drones")]


def test_jamming_is_possible_jamming_with_andrews_reason_and_a_tile(scene_client):
    report = scene_client.post("/scan", json={"scene": "jamming"}).json()["summary"]["site_report"]
    reason = "Noise floor rose 18 dB over this site's baseline and the usual sensor traffic disappeared."
    assert (report["verdict"], report["headline"], report["explain"]) == ("review", "Possible jamming", reason)
    assert report["kinds"][0] == {"kind": "Jamming", "count": 1, "worst": "needs_review"}
    entry = report["signals"][0]
    assert (entry["id"], entry["group"], entry["title"], entry["kind"]) == (
        "jamming",
        "needs_review",
        "Possible jamming",
        "Jamming",
    )
    assert "18 dB" in entry["reason"] and "ism_iot sensor bursts near 915 MHz" in entry["reason"]
    assert report["jamming"]["noise_rise_db"] == 18.0
    assert report["jamming"]["expected_missing"] == ["ism_iot sensor bursts near 915 MHz"]
    # Jamming is the band as a whole: the per-signal counts still add up to the signals.
    assert sum(report["counts"].values()) == report["total"] == 1


def test_jamming_reaches_the_chat_and_survives_a_reclassify(scene_client):
    scene_client.post("/scan", json={"scene": "jamming"})
    assert "possible jamming" in scene_client.get("/context").json()["context"]
    again = scene_client.post("/reclassify", json={"count": 1}).json()["summary"]["site_report"]
    assert again["headline"] == "Possible jamming"


def test_each_andrew_scene_plays_on_the_scan_page(client):
    for name, count in (("normal", 2), ("drone", 4), ("jamming", 1)):
        scene = client.get("/scene", params={"name": name}).json()
        assert scene["badge"] == ANDREW
        assert len(scene["signals"]) == count


# --- Profiles and review cards ----------------------------------------------------------


SHIP = {"id": "commercial_ship", "fields": {"region": "US waters", "company_cso_phone": "+1 555 0100"}}


def test_profiles_lists_both_roles_with_their_setup_fields(client):
    found = client.get("/profiles").json()["profiles"]
    assert [entry["id"] for entry in found] == ["military_site_survey", "commercial_ship"]
    assert found[1]["label"] == "Commercial ship"
    assert [field["id"] for field in found[0]["setup_fields"]][:2] == ["site_type", "region"]
    assert "contacts_in_order" not in found[0]


def test_review_card_for_the_drone_scene(scene_client):
    scene_client.post("/scan", json={"scene": "drone", "profile": "commercial_ship"})
    res = scene_client.post("/review", json={"signal_id": "d3", "profile": SHIP})
    assert res.status_code == 200
    card = res.json()["card"]
    assert (card["review_id"], card["urgency"]["label"]) == ("unexpected_drone_link", "Act now")
    assert [contact["id"] for contact in card["contacts"]] == ["ship_master", "company_cso", "navcen"]
    assert card["contacts"][1]["phone"] == "+1 555 0100"
    assert "Position: Notre Dame" in card["report_text"]


def test_review_card_for_the_jamming_assessment(scene_client):
    scene_client.post("/scan", json={"scene": "jamming"})
    card = scene_client.post(
        "/review", json={"signal_id": "jamming", "profile": {"id": "military_site_survey"}}
    ).json()["card"]
    assert card["review_id"] == "possible_jamming"
    assert card["contacts"][1]["status"] == "not_set_up"


def test_a_ship_scan_expects_marine_bands_and_records_the_profile(scene_client):
    summary = scene_client.post("/scan", json={"scene": "normal", "profile": "commercial_ship"}).json()["summary"]
    assert summary["profile"] == "commercial_ship"
    again = scene_client.post("/reclassify", json={"count": 1}).json()["summary"]
    assert again["profile"] == "commercial_ship"


def test_scene_takes_the_profile(client):
    assert client.get("/scene", params={"profile": "commercial_ship"}).status_code == 200
    res = client.get("/scene", params={"profile": "pirate"})
    assert (res.status_code, res.json()["field"]) == (400, "profile")


def test_an_unknown_profile_cannot_scan(client):
    res = client.post("/scan", json={"scene": "drone", "profile": "pirate"})
    assert res.status_code == 400 and "Known profiles" in res.json()["error"]


def test_review_needs_a_result(client):
    res = client.post("/review", json={"signal_id": "d3", "profile": SHIP})
    assert res.status_code == 400


def test_review_of_an_expected_or_missing_signal_is_a_404(scene_client):
    scene_client.post("/scan", json={"scene": "drone", "profile": "commercial_ship"})
    assert scene_client.post("/review", json={"signal_id": "d1", "profile": SHIP}).status_code == 404
    assert scene_client.post("/review", json={"signal_id": "zz", "profile": SHIP}).status_code == 404


def test_review_as_another_role_than_the_scan_is_a_409(scene_client):
    scene_client.post("/scan", json={"scene": "drone", "profile": "commercial_ship"})
    res = scene_client.post("/review", json={"signal_id": "d3", "profile": {"id": "military_site_survey"}})
    assert res.status_code == 409


def test_a_malformed_review_request_is_a_400(client):
    res = client.post("/review", json={"signal_id": "d3"})
    assert res.status_code == 400 and "profile" in res.json()["error"]


def test_polish_falls_back_when_ollama_is_offline(scene_client, monkeypatch):
    def offline(_prompt, _timeout):
        raise OSError("connection refused")

    monkeypatch.setattr(review_module, "_ask_model", offline)
    scene_client.post("/scan", json={"scene": "drone", "profile": "commercial_ship"})
    plain = scene_client.post("/review", json={"signal_id": "d3", "profile": SHIP}).json()["card"]
    tried = scene_client.post("/review", json={"signal_id": "d3", "profile": SHIP, "polish": True}).json()["card"]
    assert tried == plain


def test_clearing_forgets_the_review_facts(scene_client):
    scene_client.post("/scan", json={"scene": "drone"})
    scene_client.delete("/context")
    assert server._signals == {}


# --- Sign-in answers and the pipeline trace ---------------------------------------------

PLANT = "Critical infrastructure (power, water, comms)"


def test_scan_uses_the_site_answers_only(scene_client):
    setup = {"site_type": PLANT, "region": "Europe", "team_leader_phone": "+1 555"}
    summary = scene_client.post(
        "/scan", json={"scene": "normal", "profile": "military_site_survey", "setup": setup}
    ).json()["summary"]
    assert summary["setup"] == {"site_type": PLANT, "region": "Europe"}
    assert summary["provenance"]["site"]["name"] == "Power plant (demo site), Europe"
    assert "site_power_plant.json" in summary["provenance"]["versions"]["site_profile"]
    # A power plant does not expect 2.4 GHz Wi-Fi.
    assert summary["site_report"]["counts"]["expected"] == 0
    again = scene_client.post("/reclassify", json={"count": 2}).json()["summary"]
    assert again["setup"] == summary["setup"]


def test_scene_signals_carry_a_seven_stage_trace(client):
    scene = client.get("/scene", params={"name": "drone", "profile": "commercial_ship", "region": "Baltic"}).json()
    assert scene["location"]["name"].endswith("Baltic")
    for signal in scene["signals"]:
        assert list(signal["trace"]["stages"]) == list(trace_module.STAGES)
    flagged = next(signal for signal in scene["signals"] if signal["id"] == "d3")
    assert flagged["trace"]["stages"]["act"]["card"]["review_id"] == "unexpected_drone_link"


def test_scene_without_a_profile_has_traces_but_no_cards(client):
    scene = client.get("/scene", params={"name": "drone"}).json()
    assert all(signal["trace"]["stages"]["act"]["card"] is None for signal in scene["signals"])


def test_post_scene_puts_the_users_phones_on_the_cards(client):
    fields = {"region": "US waters", "company_cso_phone": "+1 555 0100"}
    scene = client.post("/scene", json={"name": "drone", "profile": "commercial_ship", "fields": fields}).json()
    card = next(signal for signal in scene["signals"] if signal["id"] == "d3")["trace"]["stages"]["act"]["card"]
    assert card["contacts"][1]["phone"] == "+1 555 0100"


def test_the_jamming_scene_traces_the_assessment_last(client):
    scene = client.get("/scene", params={"name": "jamming", "profile": "military_site_survey"}).json()
    stages = scene["jamming"]["trace"]["stages"]
    assert stages["detect"]["noise_rise_db"] == 18.0
    assert stages["act"]["card"]["review_id"] == "possible_jamming"
    assert len(scene["signals"]) == 1


# --- Risk summary and pacing ---------------------------------------------------------------


def test_a_scan_result_carries_the_risk_summary(scene_client):
    report = scene_client.post("/scan", json={"scene": "drone", "profile": "military_site_survey"}).json()["summary"][
        "site_report"
    ]
    found = report["risk"]
    assert {entry["level"]: entry["count"] for entry in found["levels"]} == {"urgent": 1, "soon": 0, "log": 0, "normal": 3}
    assert found["rows"]["urgent"][0]["title"] == "Possible drone link at 2.442 GHz"
    assert found["log"][-1]["key"] == "log.done"


def test_the_jamming_result_counts_the_assessment_once(scene_client):
    found = scene_client.post("/scan", json={"scene": "jamming"}).json()["summary"]["site_report"]["risk"]
    assert [row["title"] for row in found["rows"]["urgent"]] == ["Possible jamming across 902-928 MHz"]


def test_scene_gives_the_same_risk_summary_and_its_pace(client, monkeypatch):
    scene = client.get("/scene", params={"name": "drone", "profile": "military_site_survey"}).json()
    assert scene["pace_s"] == 18.0
    assert scene["risk"]["levels"][0] == {"level": "urgent", "count": 1}
    monkeypatch.setenv("ARGUS_SCAN_PACE", "25")
    assert client.get("/scene").json()["pace_s"] == 25.0


@pytest.mark.parametrize(("value", "expected"), [("1", 3.0), ("500", 120.0), ("soon", 18.0), ("6.5", 6.5)])
def test_the_scan_pace_is_kept_sensible(monkeypatch, value, expected):
    monkeypatch.setenv("ARGUS_SCAN_PACE", value)
    assert server.scan_pace_s() == expected


# --- Setup preview and uploads --------------------------------------------------------------


def preview(client, profile, fields):
    found = client.post("/contacts", json={"profile": profile, "fields": fields}).json()["contacts"]
    return [(contact["short"], contact["status"]) for contact in found]


def test_the_military_preview_calls_team_leader_then_s6(client):
    assert preview(client, "military_site_survey", {}) == [("Team leader", "not_set_up"), ("S6", "not_set_up")]
    assert preview(client, "military_site_survey", {"team_leader_phone": "+1 555 0101"}) == [
        ("Team leader", "ok"),
        ("S6", "not_set_up"),
    ]


def test_the_ship_preview_follows_the_sea_area_and_flag(client):
    gulf = "Red Sea / Gulf of Aden / Gulf of Oman / Persian Gulf"
    assert preview(client, "commercial_ship", {"region": gulf, "company_cso_phone": "+44 20 7946 0000"}) == [
        ("Officer of the watch", "on_board"),
        ("CSO", "ok"),
        ("UKMTO", "ok"),
        ("NATO Shipping Centre", "ok"),
    ]
    assert [short for short, _ in preview(client, "commercial_ship", {"region": "Baltic", "flag": "USA"})] == [
        "Officer of the watch",
        "CSO",
        "NATO Shipping Centre",
        "NAVCEN",
    ]


def test_the_preview_refuses_an_unknown_role(client):
    assert client.post("/contacts", json={"profile": "pirate"}).status_code == 400


def test_profiles_give_the_setup_sections_in_field_order(client):
    found = {entry["id"]: entry for entry in client.get("/profiles").json()["profiles"]}
    assert [section["title"] for section in found["commercial_ship"]["setup_sections"]] == [
        "Your ship",
        "Where you are",
        "Who to call",
    ]
    for entry in found.values():
        listed = [field for section in entry["setup_sections"] for field in section["fields"]]
        assert sorted(listed) == sorted(field["id"] for field in entry["setup_fields"])
        assert all(field["hint"] for field in entry["setup_fields"])


RECORDING = {"name": "my-capture.jsonl", "text": "\n".join(json.dumps(row) for row in ROWS)}
EMITTERS = {"name": "known.json", "text": json.dumps([{"name": "Ham club repeater", "low_mhz": 14.2, "high_mhz": 14.25}])}


def test_a_recording_alone_is_scanned_with_the_built_in_questions(scene_client):
    summary = scene_client.post("/scan", json={"scene": None, "data": [RECORDING]}).json()["summary"]
    assert summary["observations"] == 2
    assert summary["data_name"] == "my-capture.jsonl"
    assert summary["knowledge_name"] == "data-full.json"
    assert "scene" not in summary  # not a demo: no demo badge
    assert summary["added"]["recordings"] == ["my-capture.jsonl"]
    # The chat reads the same result.
    assert "my-capture.jsonl" in scene_client.get("/context").json()["context"]


def test_added_recordings_and_emitters_join_the_scene(scene_client):
    summary = scene_client.post(
        "/scan", json={"scene": "drone", "data": [RECORDING], "emitters": [EMITTERS]}
    ).json()["summary"]
    assert summary["observations"] == 4 + 2
    assert summary["scene"]["name"] == "drone"
    assert summary["added"] == {
        "recordings": ["my-capture.jsonl"],
        "knowledge": [],
        "emitters": ["known.json"],
        "known_emitters": 1,
    }
    known = [item for item in summary["site_report"]["signals"] if item["title"] == "Known at this site"]
    assert [item["id"] for item in known] == ["1"]  # 14.23 MHz matches the repeater
    # A later slice keeps the known emitters.
    again = scene_client.post("/reclassify", json={"count": 6}).json()["summary"]["site_report"]["signals"]
    assert any(item["title"] == "Known at this site" for item in again)


def test_uploaded_questions_replace_the_built_in_ones(scene_client):
    knowledge = {"name": "my-questions.json", "text": json.dumps(QUESTIONS)}
    summary = scene_client.post("/scan", json={"scene": None, "data": [RECORDING], "knowledge": [knowledge]}).json()[
        "summary"
    ]
    assert summary["knowledge_name"] == "my-questions.json"


def test_a_sweep_csv_can_be_scanned(scene_client):
    from tests.test_sweep import rtl_power_lines

    sweep = {"name": "sweep.csv", "text": rtl_power_lines(3, signals=[(91.4e6, 91.6e6, -30, None)])}
    summary = scene_client.post("/scan", json={"scene": None, "data": [sweep]}).json()["summary"]
    assert summary["observations"] == 1
    assert summary["site_report"]["signals"][0]["kind"] == "Radio stations"


def test_scene_previews_an_uploaded_recording(client):
    scene = client.post("/scene", json={"name": None, "data": [RECORDING], "profile": "military_site_survey"}).json()
    assert [signal["id"] for signal in scene["signals"]] == ["0", "1"]
    assert scene["badge"] is None and scene["risk"]["levels"]
    assert scene["title"].startswith("Notre Dame")


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"scene": None}, "data"),
        ({"scene": None, "data": [{"name": "bad.json", "text": "{oops"}]}, "data"),
        ({"scene": "drone", "emitters": [{"name": "bad.json", "text": "[]"}]}, "emitters"),
    ],
)
def test_bad_uploads_say_which_file_is_wrong(client, body, field):
    res = client.post("/scan", json=body)
    assert res.status_code == 400
    assert res.json()["field"] == field

def test_model_health_returns_the_class_table_and_radios(client):
    res = client.get("/model-health")
    assert res.status_code == 200
    data = res.json()
    assert data["reliability"]["classes"]["wifi"]["tier"] == "well_tested"
    assert {radio["id"] for radio in data["radios"]["radios"]} == {"hackrf_one", "rtl_sdr", "usrp_b205mini"}
    assert data["reliability"]["headline"]["window_accuracy"] == 0.9144
    assert data["reliability"]["classes"]["lora"]["most_confused_with"]["class"] == "other_ism"
    assert data["reliability"]["datasets"]["rtl_433"]["open_licence"] is False
    assert data["known_issues"]["source"].startswith("Gabriel's wave 5 data audit")
    assert len(data["known_issues"]["issues"]) == 6


def test_classified_rows_carry_reliability_in_the_report(client, monkeypatch):
    def fake_run_keeping_classifier(questions, observations, profile=None, fields=None, emitters=None):
        return [
            {**row, "lookup": result, **analysis.classifier_fields(observation)}
            for row, result, observation in zip(
                fake_run(questions, observations), lookup.check_all(observations), observations
            )
        ]

    monkeypatch.setattr(analysis, "run", fake_run_keeping_classifier)
    data = [
        {
            "id": 0,
            "center_frequency_hz": 2437000000,
            "bandwidth_hz": 20000000,
            "modulation": "unknown",
            "signal_class": "wifi",
            "sample_rate_hz": 2.4e6,
        },
        {"id": 1, "center_frequency_hz": 2441000000, "bandwidth_hz": 1000000, "modulation": "unknown"},
    ]
    summary = client.post("/classify", json=body(data=json.dumps(data))).json()["summary"]
    signals = {item["id"]: item for item in summary["site_report"]["signals"]}
    assert signals["0"]["classifier"]["tier"] == "well_tested"
    assert signals["0"]["classifier"]["compatibility"]["status"] == "not_supported"
    assert "classifier" not in signals["1"]
    assert "Signal classifier" in client.get("/context").json()["context"]


def test_demo_scan_marks_its_classes_as_placeholders(scene_client):
    signals = scene_client.post("/scan", json={"scene": "campus"}).json()["summary"]["site_report"]["signals"]
    classified = [item for item in signals if "classifier" in item]
    assert classified, "the campus demo should carry sample classes"
    assert all(item["classifier"]["source"] == "placeholder" for item in classified)
    by_id = {item["id"]: item for item in signals}
    assert by_id["0"]["classifier"]["signal_class"] == "wifi"
    assert by_id["6"]["classifier"]["signal_class"] == "gnss_jammer"
    assert "sample class for the demo" in scene_client.get("/context").json()["context"]


def test_bands_lists_what_to_watch_at_this_site(client):
    res = client.get("/bands")
    assert res.status_code == 200
    data = res.json()
    assert data["site"] == lookup.load_site()["name"]
    assert data["bands"][0]["priority"] in ("restricted", "any_signal")
    assert {"id", "name", "low_hz", "high_hz", "priority", "why"} <= set(data["bands"][0])
