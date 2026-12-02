"""HTTP service the dashboard uses to run Laya and read back what it found."""

import json
import os
import threading
import time
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from pipeline import analysis, checkpoint, review, risk, trace
from pipeline.context import build_context, build_summary, is_jamming_flagged
from pipeline.inputs import MAX_OBSERVATIONS, InputError, combine_observations, merge_knowledge
from pipeline.lookup import SITE_FIELDS, check_all, for_profile, load_profiles, provenance, site_for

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
    scene: str = "campus"
    profile: str | None = None
    setup: dict[str, str] = {}


class SceneRequest(BaseModel):
    name: str = "campus"
    profile: str | None = None
    # All sign-in answers, so each flagged signal's review card shows the user's contacts.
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


class ReclassifyRequest(BaseModel):
    count: int | None = None
    remaining: bool = False


def _uploads(value):
    return value if isinstance(value, list) else [value]


def _error(status, message, field=None):
    return JSONResponse({"error": message, "field": field}, status_code=status)


def _state():
    state = {"active": _active is not None, "running": _lock.locked()}
    return {**state, **_active} if _active else state


@app.exception_handler(RequestValidationError)
def _incomplete_request(request, exc):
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
            {"id": key, **{field: entry[field] for field in ("label", "who", "setup_fields") if field in entry}}
            for key, entry in found["profiles"].items()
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


def _signal_facts(observations, rows, jamming, profile, setup=None):
    """Facts for each flagged signal's review card, by id. Empty if the site files cannot be read."""
    try:
        bands, site = for_profile(profile, fields=setup)
    except (OSError, ValueError, KeyError):
        return {}
    found = {}
    for observation, row in zip(observations, rows):
        if row.get("lookup"):
            found[str(row["id"])] = review.signal_facts(observation, row["lookup"], bands, site)
    if is_jamming_flagged(jamming):
        found["jamming"] = review.jamming_facts(jamming, bands)
    return found


def _execute(questions, observations, names, total, offset, knowledge, data, jamming=None, profile=None, setup=None):
    """Classify one slice and, only if that succeeds, make it the current result.

    `jamming` is a scene's jamming assessment, if it has one; it is kept with the source so
    a later slice of the same scene is judged the same way. `profile` is who is using Argus,
    `setup` the sign-in answers that pick the site (site type, region).
    """
    setup = _site_setup(setup)
    global _active, _source, _signals
    if not _lock.acquire(blocking=False):
        return _error(409, "Laya is already classifying. Wait for it to finish.")
    try:
        started = time.perf_counter()
        rows = analysis.run(questions, observations, profile, setup)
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
    }
    _signals = _signal_facts(observations, rows, jamming, profile, setup)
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


def _scene_payload(name, profile, fields):
    """A scene's signals with their site check and pipeline trace (pipeline/trace.py)."""
    found, error = _scene(name)
    if error:
        return error
    if error := _profile_error(profile):
        return error
    setup = _site_setup(fields)
    try:
        observations, total = combine_observations(
            [(found["data"].name, found["data"].read_text(encoding="utf-8"))]
        )
        jamming = json.loads(found["jamming"].read_text(encoding="utf-8")) if "jamming" in found else None
    except (OSError, InputError, json.JSONDecodeError) as exc:
        return _error(500, f"The demo scene could not be read: {exc}")
    try:
        bands, site = for_profile(profile, fields=setup)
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
        "title": found["title"],
        "badge": found["badge"],
        "total": total,
        "signals": signals,
        "location": _location(profile, setup),
        "pace_s": scan_pace_s(),
    }
    if is_jamming_flagged(jamming) and bands is not None:
        # Judged on the band as a whole, so kept apart from the signals; the pipeline view shows it last.
        facts = review.jamming_facts(jamming, bands)
        facts_list.append(facts)
        payload["jamming"] = {"trace": traced({}, facts)}
    # The same summary the report will show, so the scan log and Heard so far match it.
    payload["risk"] = _risk(facts_list, profile, setup, site.get("name", found["title"])) if facts_list else None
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
    """GET /scene with every sign-in answer in the body, so phone numbers stay out of URLs."""
    return _scene_payload(request.name, request.profile, request.fields)


@app.post("/scan")
def scan(request: ScanRequest):
    """Run a built-in scene through Laya and the site check, as if the radio had just heard it."""
    found, error = _scene(request.scene)
    if error:
        return error
    if error := _profile_error(request.profile):
        return error
    try:
        knowledge_parts = [(found["knowledge"].name, found["knowledge"].read_text(encoding="utf-8"))]
        data_parts = [(found["data"].name, found["data"].read_text(encoding="utf-8"))]
        questions = merge_knowledge(knowledge_parts)
        observations, total = combine_observations(data_parts)
        jamming = json.loads(found["jamming"].read_text(encoding="utf-8")) if "jamming" in found else None
    except (OSError, json.JSONDecodeError) as exc:
        return _error(500, f"The demo scene could not be read: {exc}")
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
    )
    if isinstance(response, dict) and _active:
        badge = {"name": request.scene, "title": found["title"], "badge": found["badge"]}
        _active["summary"]["scene"] = badge
        response["summary"]["scene"] = badge
    return response


@app.post("/reclassify")
def reclassify(request: ReclassifyRequest):
    """Classify another slice of the files from the last Library run."""
    if _source is None or _active is None:
        return _error(400, "Run Laya from the Library first.")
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
        card = review.build_card(facts, profile, request.profile.fields, location=location)
    except (OSError, ValueError, KeyError) as exc:
        return _error(500, f"The review playbook could not be read: {exc}")
    if card is None:
        return _error(404, f"Signal {request.signal_id!r} is expected here, so it has no review card.")
    # The chat model and Laya share the GPU: no polish while Laya runs.
    if request.polish and not _lock.locked():
        card = review.polish(card, facts, profile)
    return {"card": card}
