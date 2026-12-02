"""HTTP service the dashboard uses: listen live with the HackRF, run Laya, and read back what was found."""

import json
import os
import threading
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from pipeline import analysis, checkpoint, direction, live_risk, live_session, reliability, review, risk, trace
from pipeline.context import build_context, build_summary, is_jamming_flagged
from pipeline.live_context import build_live_context, build_live_summary
from pipeline.live_session import LiveSession
from pipeline.inputs import MAX_OBSERVATIONS, InputError, combine_observations, merge_knowledge
from pipeline.lookup import (
    SITE_FIELDS,
    bands_to_watch,
    check_all,
    for_profile,
    load_profiles,
    provenance,
    site_for,
)
from pipeline.uploads import parse_emitters, recording_parts

app = FastAPI(title="Laya pipeline")

# One operator, one GPU: a single run at a time, and a single result kept.
# The last upload stays too, so a later run can classify a different slice.
_lock = threading.Lock()
_active = None
_source = None
# The measurements and site check behind the current result, by signal id, for review cards.
_signals = {}


class Upload(BaseModel):
    name: str
    text: str


class ClassifyRequest(BaseModel):
    knowledge: Upload | list[Upload]
    data: Upload | list[Upload]
    # Who is using Argus (data/context/user_profiles.json); changes what the site check expects.
    profile: str | None = None
    # Its sign-in answers; only site_type and region are used (they pick the site and frequency list).
    setup: dict[str, str] = {}


class ScanRequest(BaseModel):
    # A built-in scene, or None to scan only the uploaded recordings.
    scene: str | None = "campus"
    profile: str | None = None
    setup: dict[str, str] = {}
    # Files added in the app: recordings (data files or sweep CSVs), Laya question files
    # (replace the built-in ones) and lists of the site's known emitters (pipeline/uploads.py).
    data: list[Upload] = []
    knowledge: list[Upload] = []
    emitters: list[Upload] = []


class SceneRequest(BaseModel):
    name: str | None = "campus"
    profile: str | None = None
    # All sign-in answers, so each flagged signal's review card shows the user's contacts.
    fields: dict[str, str] = {}
    data: list[Upload] = []
    knowledge: list[Upload] = []
    emitters: list[Upload] = []


class ContactsRequest(BaseModel):
    profile: str
    fields: dict[str, str] = {}


class ReviewProfile(BaseModel):
    id: str
    # The answers given at sign-in (setup_fields): region, flag, phone numbers...
    fields: dict[str, str] = {}


class ReviewRequest(BaseModel):
    signal_id: str
    profile: ReviewProfile
    # Let the local chat model reword the "detected" sentence and the report.
    polish: bool = False


# Built-in scenes for the Scan button: files shipped in data/, so a demo needs no uploads.
# The badge says plainly what is being shown; it is not a live radio.
ROOT = Path(__file__).resolve().parent.parent


def scan_pace_s():
    """How long the Scan page spreads a demo scan over, in seconds (ARGUS_SCAN_PACE, default 18).

    A live capture can be quicker; this only paces the replay of a built-in scene.
    """
    try:
        pace = float(os.environ.get("ARGUS_SCAN_PACE", "18"))
    except ValueError:
        pace = 18.0
    return min(120.0, max(3.0, pace))


def _risk(facts_list, profile, fields, site_name):
    """The risk summary (pipeline/risk.py), or None if the playbook cannot be read."""
    try:
        return risk.summarize(facts_list, profile, fields, site_name)
    except (OSError, ValueError, KeyError):
        return None
ANDREW_BADGE = "Demo: illustrative scenario by Andrew, not a real capture"
SCENES = {
    "campus": {
        "title": "Notre Dame campus",
        "badge": "Demo mode: sample campus signals, not a live radio",
        "knowledge": ROOT / "data" / "data-full.json",
        "data": ROOT / "data" / "observations-site-demo.jsonl",
    },
    # Andrew's scenarios (data/contract/), converted by context_sources/scenarios.py.
    "normal": {
        "title": "Notre Dame campus",
        "badge": ANDREW_BADGE,
        "knowledge": ROOT / "data" / "data-full.json",
        "data": ROOT / "data" / "scenes" / "normal.jsonl",
    },
    "drone": {
        "title": "Notre Dame campus",
        "badge": ANDREW_BADGE,
        "knowledge": ROOT / "data" / "data-full.json",
        "data": ROOT / "data" / "scenes" / "drone.jsonl",
    },
    "jamming": {
        "title": "Notre Dame campus",
        "badge": ANDREW_BADGE,
        "knowledge": ROOT / "data" / "data-full.json",
        "data": ROOT / "data" / "scenes" / "jamming.jsonl",
        # Jamming is judged on the band as a whole, so it comes with its own assessment.
        "jamming": ROOT / "data" / "scenes" / "jamming-assessment.json",
    },
}


class LiveRole(BaseModel):
    """Who is listening, for the live risk report: the role, its site answers and the
    site's authorised-devices list (known emitters added in the app)."""

    profile: str | None = None
    setup: dict[str, str] = {}
    emitters: list[Upload] = []


class LiveStartRequest(LiveRole):
    source: str = "radio"


class ReclassifyRequest(BaseModel):
    count: int | None = None
    remaining: bool = False


# Who is listening (POST /live/start, /live/role), and how long each live device has stayed.
_live_role = {"profile": None, "setup": {}, "emitters": []}
_device_clock = live_risk.DeviceClock()


def _polish_enabled():
    """The chat model rewording review cards is off unless ARGUS_POLISH is set (1, true, yes or on)."""
    return os.environ.get("ARGUS_POLISH", "").strip().lower() in {"1", "true", "yes", "on"}


def _live_update(snapshot):
    """Each live result becomes the current one, so the chat answers from what the radio hears now.

    It also carries the risk report for the signed-in role (pipeline/live_risk.py), so the
    Overview, its review cards and the chat all read the same live result.
    """
    global _active, _source, _signals
    summary = build_live_summary(snapshot)
    profile, setup = _live_role["profile"], _live_role["setup"]
    try:
        report, facts = live_risk.build(snapshot, _device_clock, profile, setup, _live_role["emitters"])
    except (OSError, ValueError, KeyError):
        report, facts = None, {}
    context_text = build_live_context(snapshot)
    if report is not None:
        summary["site_report"] = report
        context_text += "\n\n" + risk.context_lines(report["risk"])
    summary.update(profile=profile, setup=setup, provenance=_provenance(profile, setup))
    _active = {"summary": summary, "context": context_text}
    _signals = facts
    _source = None


_live = LiveSession(on_update=_live_update)


def _uploads(value):
    return value if isinstance(value, list) else [value]


def _error(status, message, field=None):
    return JSONResponse({"error": message, "field": field}, status_code=status)


def _state():
    state = {"active": _active is not None, "running": _lock.locked()}
    return {**state, **_active} if _active else state


@app.exception_handler(RequestValidationError)
def _incomplete_request(request, exc):
    if "/live/" in request.url.path:
        return _error(400, 'Say which source to listen with: "radio" or "replay".')
    if request.url.path.rstrip("/").endswith("/reclassify"):
        return _error(400, "Say how many rows to classify, as a whole number.")
    if request.url.path.rstrip("/").endswith("/review"):
        return _error(400, "Say which signal to review and who is asking (profile id and setup fields).")
    return _error(400, "Both a knowledge file and a data file are required.")


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/context")
def context():
    """The current classification, as the chat model reads it."""
    return _state()


@app.get("/live")
def live():
    """What the radio has heard so far: each stop, the labels over recent passes, and the alerts.

    `report` is the live risk report for the signed-in role (the Overview's), when there is one.
    """
    snapshot = _live.snapshot()
    summary = (_active or {}).get("summary") or {}
    report = summary.get("site_report") if summary.get("kind") == "live" else None
    return {**snapshot, "report": report}


@app.get("/live/history")
def live_history():
    """Recent spectra per stop, newest first (one per pass), for the waterfall."""
    return _live.waterfall()


_device_cache = {"at": 0.0, "source": None, "device": None}
DEVICE_CACHE_S = 5.0


@app.get("/live/device")
def live_device(source: str = "radio"):
    """What would listen: the HackRF (serial, firmware, or why it cannot be found) or the saved recordings.

    While listening, the device the session started with: the radio cannot be probed while in use."""
    snapshot = _live.snapshot()
    if snapshot["listening"] and snapshot["device"]:
        return snapshot["device"]
    now = time.monotonic()
    if _device_cache["source"] == source and now - _device_cache["at"] < DEVICE_CACHE_S:
        return _device_cache["device"]
    device = live_session.replay_device() if source == "replay" else live_session.probe_radio()
    _device_cache.update(at=now, source=source, device=device)
    return device


def _set_live_role(request):
    """Remember who is listening; None if fine, else the error response."""
    if error := _profile_error(request.profile):
        return error
    try:
        emitters = parse_emitters(_parts(request.emitters))
    except InputError as exc:
        return _error(400, str(exc), exc.field)
    _live_role.update(profile=request.profile, setup=_site_setup(request.setup), emitters=emitters)
    return None


@app.post("/live/role")
def live_role(request: LiveRole):
    """Who is listening, and the site's authorised devices: the live report is rebuilt with them."""
    if error := _set_live_role(request):
        return error
    _live_update(_live.snapshot())
    return live()


@app.post("/live/start")
def live_start(request: LiveStartRequest):
    """Start listening: "radio" is the HackRF, "replay" plays saved recordings instead. Receive only."""
    if error := _set_live_role(request):
        return error
    _device_clock.reset()
    try:
        return _live.start(request.source)
    except RuntimeError as exc:
        return _error(409, str(exc))
    except Exception as exc:  # no radio software, a missing replay folder, a broken model file
        return _error(400, f"Could not start listening: {exc}")


@app.post("/live/stop")
def live_stop():
    return _live.stop()


@app.delete("/context")
def clear():
    global _active, _source, _signals
    _active = None
    _source = None
    _signals = {}
    return _state()


def _profile_error(profile):
    """None if `profile` is empty or known; otherwise a 400 naming the known ones."""
    if not profile:
        return None
    try:
        known = load_profiles()["profiles"]
    except (OSError, ValueError, KeyError):
        return _error(500, "The user profiles file could not be read.")
    if profile not in known:
        return _error(400, f"Unknown profile {profile!r}. Known profiles: {', '.join(known)}.", "profile")
    return None


@app.get("/profiles")
def profiles():
    """Who can use Argus (data/context/user_profiles.json): the sign-in page's cards and setup fields."""
    try:
        found = load_profiles()
    except (OSError, ValueError) as exc:
        return _error(500, f"The user profiles file could not be read: {exc}")
    return {
        "profiles": [
            {
                "id": key,
                **{field: entry[field] for field in ("label", "who", "lands_on", "setup_fields", "setup_sections") if field in entry},
            }
            for key, entry in found["profiles"].items()
        ]
    }


@app.post("/contacts")
def contacts_preview(request: ContactsRequest):
    """Who a role's review cards will call, in order, for the setup screen's preview."""
    if error := _profile_error(request.profile):
        return error
    found = review.contacts(request.profile, request.fields, load_profiles())
    return {
        "contacts": [
            {key: contact[key] for key in ("id", "short", "name", "status") if key in contact} for contact in found
        ]
    }


def _names(knowledge, data):
    return {
        "knowledge": ", ".join(name for name, _text in knowledge),
        "data": ", ".join(name for name, _text in data),
    }


def _site_setup(fields):
    """The sign-in answers the site check uses (site type and region), without empty ones."""
    return {key: str(fields[key]) for key in SITE_FIELDS if (fields or {}).get(key)}


def _provenance(profile=None, setup=None):
    """Site, coordinates and file versions behind a result, so a packet can say what it used.

    None if the site profile or band table cannot be read; the result itself still stands.
    """
    try:
        found = provenance(profile=profile, fields=setup)
    except (OSError, ValueError, KeyError):
        return None
    found["versions"]["model"] = checkpoint.label()
    return found


def _location(profile=None, setup=None):
    """Where the sensor is, from the site profile. Never from a GPS fix or the browser.

    None if the site profile cannot be read.
    """
    try:
        site = site_for(profile, setup)
    except (OSError, ValueError, KeyError):
        return None
    location = {"name": site.get("name", "this site"), "source": "site_profile"}
    for key in ("latitude", "longitude"):
        if isinstance(site.get(key), (int, float)):
            location[key] = site[key]
    return location


def _signal_facts(observations, rows, jamming, profile, setup=None, emitters=None):
    """Facts for each flagged signal's review card, by id. Empty if the site files cannot be read."""
    try:
        bands, site = for_profile(profile, fields=setup, emitters=emitters)
    except (OSError, ValueError, KeyError):
        return {}
    found = {}
    for observation, row in zip(observations, rows):
        if row.get("lookup"):
            found[str(row["id"])] = review.signal_facts(observation, row["lookup"], bands, site)
    if is_jamming_flagged(jamming):
        found["jamming"] = review.jamming_facts(jamming, bands)
    return found


def _execute(
    questions, observations, names, total, offset, knowledge, data, jamming=None, profile=None, setup=None, emitters=None
):
    """Classify one slice and, only if that succeeds, make it the current result.

    `jamming` is a scene's jamming assessment, if it has one; it is kept with the source so
    a later slice of the same scene is judged the same way. `profile` is who is using Argus,
    `setup` the sign-in answers that pick the site (site type, region), and `emitters` the
    site's known emitters added in the app.
    """
    setup = _site_setup(setup)
    global _active, _source, _signals
    if not _lock.acquire(blocking=False):
        return _error(409, "Laya is already classifying. Wait for it to finish.")
    try:
        started = time.perf_counter()
        rows = analysis.run(questions, observations, profile, setup, emitters)
        seconds = time.perf_counter() - started
    except InputError as exc:
        return _error(400, str(exc), exc.field)
    except analysis.OllamaError as exc:
        return _error(502, str(exc))
    except Exception as exc:
        return _error(500, f"Laya failed: {exc}")
    finally:
        _lock.release()
    summary = build_summary(names, questions, rows, total, seconds, offset, jamming)
    summary["provenance"] = _provenance(profile, setup)
    summary["profile"] = profile
    summary["setup"] = setup
    _active = {
        "summary": summary,
        "context": build_context(names, questions, rows, total, offset, jamming),
        "offset": offset,
        "count": len(rows),
    }
    _source = {
        "knowledge": knowledge,
        "data": data,
        "names": names,
        "jamming": jamming,
        "profile": profile,
        "setup": setup,
        "emitters": emitters,
    }
    _signals = _signal_facts(observations, rows, jamming, profile, setup, emitters)
    if summary.get("site_report"):
        summary["site_report"]["risk"] = _risk(list(_signals.values()), profile, setup, summary["site_report"]["site"])
    return {"summary": summary}


@app.post("/classify")
def classify(request: ClassifyRequest):
    """Run Laya on the first 100 rows and make the result the current one."""
    knowledge = _uploads(request.knowledge)
    data = _uploads(request.data)
    if not knowledge or not data:
        return _error(400, "Both a knowledge file and a data file are required.")
    if error := _profile_error(request.profile):
        return error
    knowledge_parts = [(item.name, item.text) for item in knowledge]
    data_parts = [(item.name, item.text) for item in data]
    try:
        questions = merge_knowledge(knowledge_parts)
        observations, total = combine_observations(data_parts)
    except InputError as exc:
        return _error(400, str(exc), exc.field)
    return _execute(
        questions,
        observations,
        _names(knowledge_parts, data_parts),
        total,
        0,
        knowledge_parts,
        data_parts,
        profile=request.profile,
        setup=request.setup,
    )


def _scene(name):
    scene = SCENES.get(name)
    if scene is None:
        return None, _error(404, f"Unknown scene {name!r}. Known scenes: {', '.join(SCENES)}.")
    return scene, None


DEFAULT_KNOWLEDGE = ROOT / "data" / "data-full.json"


def _parts(uploads):
    return [(item.name, item.text) for item in uploads]


def _inputs(scene_name, data=(), knowledge=(), emitters=()):
    """What a scan reads: a built-in scene and/or uploaded files. Returns (inputs, error response).

    Uploaded recordings are added to the scene's signals (or scanned alone without a scene);
    uploaded question files replace the built-in ones; emitter lists are the site's known emitters.
    """
    found = None
    if scene_name:
        found, error = _scene(scene_name)
        if error:
            return None, error
    try:
        added = recording_parts(_parts(data))
        known = parse_emitters(_parts(emitters))
    except InputError as exc:
        return None, _error(400, str(exc), exc.field)
    if found is None and not added:
        return None, _error(400, "Add a recording to scan, or pick a built-in scene.", "data")
    try:
        data_parts = ([(found["data"].name, found["data"].read_text(encoding="utf-8"))] if found else []) + added
        jamming = json.loads(found["jamming"].read_text(encoding="utf-8")) if found and "jamming" in found else None
        default = found["knowledge"] if found else DEFAULT_KNOWLEDGE
        knowledge_parts = _parts(knowledge) or [(default.name, default.read_text(encoding="utf-8"))]
    except (OSError, json.JSONDecodeError) as exc:
        return None, _error(500, f"The built-in files could not be read: {exc}")
    return {
        "scene": found,
        "knowledge": knowledge_parts,
        "data": data_parts,
        "jamming": jamming,
        "emitters": known,
        "added": {
            "recordings": [name for name, _text in added],
            "knowledge": [item.name for item in knowledge],
            "emitters": [item.name for item in emitters],
            "known_emitters": len(known),
        },
    }, None


def _scene_payload(name, profile, fields, data=(), knowledge=(), emitters=()):
    """A scene's signals (and any uploaded recordings) with their site check, trace and risk summary."""
    inputs, error = _inputs(name, data, knowledge, emitters)
    if error:
        return error
    if error := _profile_error(profile):
        return error
    found = inputs["scene"]
    jamming = inputs["jamming"]
    setup = _site_setup(fields)
    try:
        observations, total = combine_observations(inputs["data"])
    except InputError as exc:
        return _error(400, str(exc), exc.field)
    location = _location(profile, setup)
    title = found["title"] if found else (location or {}).get("name", "this site")
    try:
        bands, site = for_profile(profile, fields=setup, emitters=inputs["emitters"])
        lookups = check_all(observations, bands, site)
    except (OSError, ValueError, KeyError):
        # A broken band table or site file should not stop the animation; dots stay uncolored.
        bands = site = None
        lookups = [None] * len(observations)

    def traced(observation, facts):
        try:
            card = review.build_card(facts, profile, fields, location=_location(profile, setup)) if profile else None
        except (OSError, ValueError, KeyError):
            card = None
        return trace.signal_trace(observation, facts, card)

    signals = []
    facts_list = []
    for row, lookup in zip(observations, lookups):
        signal = {"id": str(row["id"]), "frequency_hz": row["center_frequency_hz"]}
        if lookup:
            signal.update(kind=lookup["kind"], title=lookup["title"], triage=lookup["triage"])
            facts = review.signal_facts(row, lookup, bands, site)
            facts_list.append(facts)
            signal["trace"] = traced(row, facts)
        signals.append(signal)
    payload = {
        "name": name,
        "title": title,
        "badge": found["badge"] if found else None,
        "total": total,
        "signals": signals,
        "location": location,
        "pace_s": scan_pace_s(),
        "added": inputs["added"],
    }
    if is_jamming_flagged(jamming) and bands is not None:
        # Judged on the band as a whole, so kept apart from the signals; the pipeline view shows it last.
        facts = review.jamming_facts(jamming, bands)
        facts_list.append(facts)
        payload["jamming"] = {"trace": traced({}, facts)}
    # The same summary the report will show, so the scan log and Heard so far match it.
    payload["risk"] = _risk(facts_list, profile, setup, site.get("name", title)) if facts_list else None
    return payload


@app.get("/scene")
def scene(name: str = "campus", profile: str | None = None, site_type: str | None = None, region: str | None = None):
    """What the Scan button will play: title, badge and each signal, for the animation.

    Each signal carries its site-check result (kind, title, triage) and its pipeline trace,
    so the scan page can show every stage before Laya finishes. The site check is plain
    rules, so this is instant. POST /scene takes all sign-in answers, for review cards
    with the user's own phone numbers.
    """
    return _scene_payload(name, profile, {"site_type": site_type, "region": region})


@app.post("/scene")
def scene_with_fields(request: SceneRequest):
    """GET /scene with every sign-in answer in the body, so phone numbers stay out of URLs.

    It also takes the files added in the app, so the Scan page can play an uploaded recording.
    """
    return _scene_payload(
        request.name, request.profile, request.fields, request.data, request.knowledge, request.emitters
    )


def _direction():
    """GET /direction's summary: the simulation's picture with the playbook's first-step rules.

    {"available": false} when the simulation is not running or its files cannot be read.
    """
    try:
        rules = review.load_playbook()["by_id"]["unexpected_drone_link"].get("first_step_by_direction")
    except (OSError, ValueError, KeyError):
        rules = None
    try:
        return direction.summarize(direction.fetch(), rules)
    except Exception:  # an odd picture from the simulation must never break the app
        return {"available": False}


@app.get("/direction")
def direction_picture():
    """Direction to each drone, from Juan Maddela's squad simulation (direction-sim/, ARGUS_DIRECTION_URL).

    Simulated squad gear with assumed performance, not live data. Per threat: band, protocol,
    compass direction and bearing, distance text and band, trend, uncertainty, how it was
    located, the simulation's actions, and the first step the playbook's rules pick.
    """
    return _direction()


@app.get("/model-health")
def model_health():
    """How reliable each classifier class is, which radios suit it (data/context/, from
    scripts/build_reliability.py), and the known issues (data/context/known_issues.json).
    Read-only; nothing here runs a model."""
    found = reliability.load()
    if found is None:
        return _error(404, "No model reliability data. Run python scripts/build_reliability.py.")
    return {**found, "known_issues": reliability.load_known_issues()}


@app.get("/bands")
def bands(profile: str | None = None, site_type: str | None = None, region: str | None = None):
    """The bands to keep an eye on at this site, most urgent first (pipeline/lookup.py bands_to_watch).

    For the signed-in role and its site answers, like the site check (a ship also watches
    marine bands). From the band table and the site profile only; nothing here runs a model."""
    if error := _profile_error(profile):
        return error
    try:
        band_table, site = for_profile(profile, fields=_site_setup({"site_type": site_type, "region": region}))
    except (OSError, ValueError, KeyError) as exc:
        return _error(500, f"The band table or site profile could not be read: {exc}")
    return {"site": site.get("name", "this site"), "bands": bands_to_watch(band_table, site)}


@app.post("/scan")
def scan(request: ScanRequest):
    """Run a built-in scene, uploaded recordings, or both, through Laya and the site check."""
    inputs, error = _inputs(request.scene, request.data, request.knowledge, request.emitters)
    if error:
        return error
    if error := _profile_error(request.profile):
        return error
    found = inputs["scene"]
    knowledge_parts, data_parts, jamming = inputs["knowledge"], inputs["data"], inputs["jamming"]
    try:
        questions = merge_knowledge(knowledge_parts)
        observations, total = combine_observations(data_parts)
    except InputError as exc:
        return _error(400, str(exc), exc.field)
    response = _execute(
        questions,
        observations,
        _names(knowledge_parts, data_parts),
        total,
        0,
        knowledge_parts,
        data_parts,
        jamming,
        request.profile,
        request.setup,
        inputs["emitters"],
    )
    if isinstance(response, dict) and _active:
        _active["summary"]["added"] = inputs["added"]
        if found:
            # The demo badge, so a built-in scene is never mistaken for a real recording.
            _active["summary"]["scene"] = {"name": request.scene, "title": found["title"], "badge": found["badge"]}
        response["summary"] = _active["summary"]
    return response


@app.post("/reclassify")
def reclassify(request: ReclassifyRequest):
    """Classify another slice of the files from the last scan."""
    if _source is None or _active is None:
        return _error(400, "Scan first, from the Scan page.")
    if request.count is not None and request.count < 1:
        return _error(400, "The number of rows must be at least 1.")
    total = _active["summary"]["total_rows"]
    if request.remaining:
        offset = _active["offset"] + _active["count"]
        available = total - offset
        if available < 1:
            return _error(400, "Every row has already been classified.")
        limit = available if request.count is None else min(request.count, available)
    else:
        if total < 1:
            return _error(400, "The file has no observations.")
        limit = min(MAX_OBSERVATIONS if request.count is None else request.count, total)
        offset = 0
    try:
        questions = merge_knowledge(_source["knowledge"])
        observations, total = combine_observations(_source["data"], limit=limit, offset=offset)
    except InputError as exc:
        return _error(400, str(exc), exc.field)
    if not observations:
        return _error(400, "There are no rows in that range.")
    return _execute(
        questions,
        observations,
        _source["names"],
        total,
        offset,
        _source["knowledge"],
        _source["data"],
        _source.get("jamming"),
        _source.get("profile"),
        _source.get("setup"),
        _source.get("emitters"),
    )


@app.post("/review")
def review_card(request: ReviewRequest):
    """The review card for one flagged signal of the current result: what to do, who to call.

    Built from data/context/review_playbook.json and the user's profile, with no chat model.
    With `polish`, the local chat model may reword the "detected" sentence and the report;
    if it is busy, slow or offline the card comes back as the playbook wrote it.
    """
    if _active is None:
        return _error(400, "Scan first: there is no result to review.")
    profile = request.profile.id
    if error := _profile_error(profile):
        return error
    used = _active["summary"].get("profile")
    if used and used != profile:
        return _error(409, "This result was checked for another role. Scan again to review it as this one.", "profile")
    facts = _signals.get(request.signal_id)
    if facts is None:
        return _error(404, f"Signal {request.signal_id!r} is not in the current result.")
    try:
        location = _location(profile, _active["summary"].get("setup"))
        card = review.build_card(
            facts, profile, request.profile.fields, location=location, direction=_direction()
        )
    except (OSError, ValueError, KeyError) as exc:
        return _error(500, f"The review playbook could not be read: {exc}")
    if card is None:
        return _error(404, f"Signal {request.signal_id!r} is expected here, so it has no review card.")
    # The chat model and Laya share the GPU: no polish while Laya runs.
    if request.polish and _polish_enabled() and not _lock.locked():
        card = review.polish(card, facts, profile)
    # Off by default (ARGUS_POLISH): the page then never asks for a rewording.
    return {"card": card, "polish_available": _polish_enabled()}
