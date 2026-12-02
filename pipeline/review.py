"""Review cards: what to do about a flagged signal, for the person using Argus.

The site check (pipeline/lookup.py) decides whether a signal needs a look. This module
picks the matching review from data/context/review_playbook.json and fills it in for
the user's profile (data/context/user_profiles.json): steps, contacts, what to report.
It is plain rules over those two files, so the same signal and profile always give the
same card, with no chat model involved.

An optional polish step (polish()) lets the local chat model reword two fields, the
"detected" sentence and the prefilled report, under the playbook's llm_rules. It never
touches contacts, steps or the verdict, and falls back to the playbook text when the
model is slow, offline or answers with anything it was not given.

Try it on the demo scenes without Laya or Ollama:

    python -m pipeline.review data/scenes/drone.jsonl commercial_ship
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from pipeline import direction as direction_sim
from pipeline import lookup
from pipeline.context import GROUP_WORDS
from pipeline.lookup import EXPECTED, REVIEW, UNKNOWN

PLAYBOOK_FILE = lookup.CONTEXT / "review_playbook.json"

# A classifier answer below this is "not sure" (same threshold as Laya's low-confidence list).
LOW_CONFIDENCE = 0.5
# A signal wider than this, with no known source, in a band the site relies on, may be jamming.
WIDE_HZ = 1e6
# Flag-state entries that mean a US-flag ship (compared lower-case, without dots).
US_FLAGS = {"us", "usa", "united states", "united states of america", "america"}
UNCLASSIFIED = {"", "unknown", "none", "?"}
DRONE_TITLES = {"Possible drone", "Drone with no ID", "Drone that identified itself"}
# Devices an authorised-devices list covers: the classifier's labels for them.
DEVICE_LABELS = {"wifi": "Wi-Fi", "bluetooth": "Bluetooth"}
# A network name or maker that says the device is a Starlink terminal or router.
STARLINK = re.compile(r"starlink|spacex|space exploration tech", re.IGNORECASE)

# Missing facts: a "({x})" aside is dropped; elsewhere the placeholder becomes these words.
FALLBACK = {"band_name": "this band", "frequency": "an unmeasured frequency", "confidence": "not", "device": "wireless"}

CHARACTERISTIC_LABELS = {
    "frequency": "Frequency",
    "bandwidth": "Width",
    "strength_vs_noise": "Strength vs noise",
    "distance": "Rough distance",
    "direction": "Direction (simulated)",
    "pattern": "Pattern",
    "first_seen": "First seen",
    "duration": "Duration",
    "classifier_label": "Classifier label",
    "classifier_confidence": "Classifier confidence",
    "site_check": "Site check",
    "judge": "Judge",
}

# The playbook card is shown at once; the reworded one replaces it if it arrives in time.
# Set ARGUS_POLISH_TIMEOUT_S for a slow machine (a 7B model on the CPU takes about 30 s).
POLISH_TIMEOUT_S = float(os.environ.get("ARGUS_POLISH_TIMEOUT_S", "30"))


def load_playbook(path=PLAYBOOK_FILE):
    playbook = json.loads(Path(path).read_text(encoding="utf-8"))
    playbook["by_id"] = {entry["id"]: entry for entry in playbook["reviews"]}
    return playbook


def _mhz(hertz):
    return lookup._mhz(hertz)


def final_verdict(facts):
    """The group a signal is judged by.

    For now this is the site check's group. When the combined verdict (feat/combined-verdict)
    lands, its final verdict replaces this, and `facts["agree"]` says whether the two agreed.
    """
    return facts["group"]


# --- Facts: everything a card may show about one signal -----------------------------------


def signal_facts(observation, result, bands, site):
    """The facts about one signal: its measurements and its site-check result."""
    by_id = {band["id"]: band for band in bands}
    matches = list(result.get("matches") or [])
    facts = {
        "id": str(observation.get("id")),
        "group": result["triage"],
        "title": result.get("title", ""),
        "kind": result.get("kind", ""),
        "reason": result.get("reason", ""),
        "check_next": result.get("check_next", ""),
        "protected": bool(result.get("protected")),
        "matches": matches,
        "band_name": by_id[matches[0]]["name"] if matches and matches[0] in by_id else None,
        # A band the site relies on: one it normally hears.
        "relied_on": any(band in site.get("expected_bands", []) for band in matches),
        "jamming": False,
        # The site or ship has a list of authorised devices (known emitters added in the app).
        "authorized_list": bool(site.get("known_emitters")),
    }
    for key in (
        "center_frequency_hz",
        "bandwidth_hz",
        "snr_db",
        "hopping",
        "duty_cycle",
        "pulse_interval_s",
        "burst_duration_s",
        "first_seen",
        "last_seen",
        "signal_class",
        "class_confidence",
        "class_source",
        "agree",
        "judge",
        # Live radio (pipeline/live_risk.py): signal strength, rough distance, Wi-Fi frames, how long it stayed.
        "level_db",
        "distance",
        "rule_class",
        "wifi_frames",
        "seen_for_s",
        # From a recording that decoded them: what the device says about itself.
        "network_name",
        "ssid",
        "maker",
    ):
        if observation.get(key) is not None:
            facts[key] = observation[key]
    return facts


def jamming_facts(jamming, bands):
    """A scene's jamming assessment as facts. It covers a band, not one signal."""
    band = jamming.get("band") or {}
    low, high = band.get("min_hz"), band.get("max_hz")
    facts = {
        "id": "jamming",
        "group": REVIEW,
        "title": "Possible jamming",
        "kind": "Jamming",
        "reason": jamming.get("reason") or "The noise floor on this band rose and the usual traffic disappeared.",
        "check_next": "",
        "protected": False,
        "matches": [],
        "band_name": None,
        "relied_on": True,
        "jamming": True,
    }
    if low and high:
        middle = (low + high) / 2
        facts["center_frequency_hz"] = middle
        facts["bandwidth_hz"] = high - low
        facts["range"] = f"{low / 1e6:g}-{high / 1e6:g} MHz"
        named = sorted(
            (entry for entry in bands if entry["low_hz"] <= middle <= entry["high_hz"]),
            key=lambda entry: entry["high_hz"] - entry["low_hz"],
        )
        if named:
            facts["band_name"] = named[0]["name"]
    if isinstance(jamming.get("noise_rise_db"), (int, float)):
        facts["noise_rise_db"] = jamming["noise_rise_db"]
    missing = jamming.get("expected_missing") or []
    if missing:
        facts["reason"] += f" Usually heard here but missing: {'; '.join(missing)}."
    return facts


# --- Which review -------------------------------------------------------------------------


def _classified(facts):
    """The classifier's label, unless it is missing or only a band-based sample."""
    label = str(facts.get("signal_class") or "").strip().lower()
    if facts.get("class_source") == "placeholder":
        return ""
    return label


def device_kind(facts):
    """"wifi" or "bluetooth" when a model (not a band-based sample) named the signal so, else None."""
    for label in (_classified(facts), str(facts.get("rule_class") or "").lower()):
        if label in DEVICE_LABELS:
            return label
    return None


def is_unauthorized(facts):
    """A Wi-Fi or Bluetooth device the site's authorised list does not cover.

    Only when a list was added: with no list there is nothing to compare against. Wi-Fi
    counts only when Wi-Fi frames were confirmed (pipeline.signal_level.wifi_frames),
    because a wide, flat Wi-Fi guess can be the noise floor.
    """
    kind = device_kind(facts)
    if not kind or not facts.get("authorized_list") or facts.get("title") == "Known at this site":
        return False
    return kind != "wifi" or (facts.get("wifi_frames") or 0) > 0


def looks_like_starlink(facts):
    return any(STARLINK.search(str(facts.get(key) or "")) for key in ("network_name", "ssid", "maker"))


def review_id(facts):
    """The playbook review for a flagged signal, or None for a signal that is expected here.

    First match wins, most urgent first, so a drone in a safety band reads as a drone. A
    Wi-Fi or Bluetooth device is normal by band, but not if the site's list leaves it out.
    """
    if facts.get("jamming"):
        return "possible_jamming"
    if final_verdict(facts) == EXPECTED:
        return "unauthorized_device" if is_unauthorized(facts) else None
    label = _classified(facts)
    matches = set(facts.get("matches") or [])
    if "gnss_l1" in matches or label == "gnss_jammer":
        return "gnss_band_signal"
    if "epirb_406" in matches:
        return "distress_beacon"
    if facts.get("title") in DRONE_TITLES or label == "drone_link":
        return "unexpected_drone_link"
    if (
        facts.get("title") == "Doesn't fit its band"
        and (facts.get("bandwidth_hz") or 0) > WIDE_HZ
        and facts.get("relied_on")
    ):
        return "possible_jamming"
    if "ais" in matches:
        return "ais_band_anomaly"
    if facts.get("protected"):
        return "protected_band_activity"
    if facts.get("agree") is False:
        return "layers_disagree"
    confidence = facts.get("class_confidence")
    if facts.get("class_source") != "placeholder" and (
        (facts.get("signal_class") is not None and label in UNCLASSIFIED)
        or (isinstance(confidence, (int, float)) and confidence < LOW_CONFIDENCE)
    ):
        return "low_confidence"
    return "unknown_signal"


# --- Filling in the card ------------------------------------------------------------------


def _percent(value):
    return f"{value * 100:.0f}%" if isinstance(value, (int, float)) else None


def placeholders(facts):
    """Values for {placeholders} in the playbook text; a missing fact is None."""
    centre = _mhz(facts["center_frequency_hz"]) if facts.get("center_frequency_hz") else None
    frequency = facts.get("range") or centre
    if facts.get("range") and facts.get("range") in (facts.get("band_name") or ""):
        frequency = centre  # "902-928 MHz ISM band (915 MHz)", not the range twice
    kind = device_kind(facts)
    return {
        "frequency": frequency,
        "band_name": facts.get("band_name"),
        "confidence": _percent(facts.get("class_confidence")),
        "device": DEVICE_LABELS.get(kind) if kind else None,
    }


def distance_text(facts):
    """Gabriel's rough distance from signal strength ("~8 m") as "About 8 m", or None."""
    distance = str(facts.get("distance") or "").strip().lstrip("~").strip()
    return f"About {distance}" if distance else None


def fill(template, values):
    """Fill {placeholders}. A missing value drops its "({x})" aside, or reads as FALLBACK words."""
    for name, value in values.items():
        if value is None:
            template = re.sub(r"\s*\(\{" + name + r"\}[^)]*\)", "", template)
            template = template.replace("{" + name + "}", FALLBACK.get(name, ""))
        else:
            template = template.replace("{" + name + "}", str(value))
    return template


def _pattern(facts):
    parts = []
    if facts.get("hopping") is True:
        parts.append("hopping between channels")
    elif facts.get("hopping") is False:
        parts.append("steady on one channel")
    duty = facts.get("duty_cycle")
    if isinstance(duty, (int, float)):
        if duty < lookup.PULSED_DUTY_CYCLE and facts.get("pulse_interval_s"):
            parts.append("short pulses at a steady interval")
        else:
            parts.append(f"on {duty * 100:.0f}% of the time")
    if facts.get("jamming"):
        parts.append("raised noise across the whole band")
    return ", ".join(parts) or None


def characteristics(facts, wanted):
    """The playbook's characteristics that this signal has a value for, in playbook order."""
    duration = facts.get("burst_duration_s")
    if isinstance(duration, (int, float)):
        duration = f"{duration:.3g} s"
    elif facts.get("last_seen") and facts.get("last_seen") != facts.get("first_seen"):
        duration = f"until {facts['last_seen']}"
    else:
        duration = None
    if isinstance(facts.get("snr_db"), (int, float)):
        strength = f"{facts['snr_db']:.0f} dB above the noise"
    elif isinstance(facts.get("noise_rise_db"), (int, float)):
        strength = f"noise up {facts['noise_rise_db']:g} dB"
    else:
        strength = None
    label = facts.get("signal_class")
    if label and facts.get("class_source") == "placeholder":
        label = f"{label} (sample by band, not a model result)"
    values = {
        "frequency": facts.get("range") or placeholders(facts)["frequency"],
        "bandwidth": _mhz(facts["bandwidth_hz"]) if facts.get("bandwidth_hz") else None,
        "strength_vs_noise": strength,
        "distance": distance_text(facts),
        "direction": facts.get("direction_text"),
        "pattern": _pattern(facts),
        "first_seen": facts.get("first_seen"),
        "duration": duration,
        "classifier_label": label,
        "classifier_confidence": _percent(facts.get("class_confidence")),
        "site_check": f"{GROUP_WORDS[final_verdict(facts)]}: {facts['title']}" if facts.get("title") else None,
        "judge": facts.get("judge"),
    }
    return [
        {"id": key, "label": CHARACTERISTIC_LABELS.get(key, key), "value": str(values[key])}
        for key in wanted
        if values.get(key) is not None
    ]


def is_us_flag(flag):
    return str(flag or "").strip().lower().replace(".", "") in US_FLAGS


def contacts(profile_id, fields, profiles):
    """Who to call, in order: the profile's own contacts, then its sea area's, then NAVCEN for US-flag ships.

    A configurable contact takes its phone from the setup field `<contact>_phone`; with none
    set, its status is "not_set_up". A contact on board with no phone is "on_board".
    """
    profile = profiles["profiles"][profile_id]
    directory = profiles["contacts"]
    fields = fields or {}
    ids = list(profile.get("contacts_in_order", []))
    ids += profile.get("region_contacts", {}).get(fields.get("region"), [])
    if is_us_flag(fields.get("flag")):
        ids += profile.get("us_flag_also", [])
    found = []
    for contact_id in dict.fromkeys(ids):
        entry = directory.get(contact_id)
        if entry is None:
            continue
        contact = {"id": contact_id, "name": entry["name"], "short": entry.get("short") or entry["name"]}
        for key in ("phone", "phone_alt", "email", "web", "hours", "for", "note"):
            if entry.get(key):
                contact[key] = entry[key]
        if entry.get("configurable"):
            phone = str(fields.get(f"{contact_id}_phone") or "").strip()
            if phone:
                contact["phone"] = phone
        if contact.get("phone"):
            contact["status"] = "ok"
        elif entry.get("configurable"):
            contact["status"] = "not_set_up"
        else:
            contact["status"] = "on_board"
        found.append(contact)
    return found


def _contact_line(contact):
    if contact["status"] == "not_set_up":
        phone = "phone not set up yet"
    elif contact["status"] == "on_board":
        phone = "on board"
    else:
        phone = contact["phone"]
    return f"- {contact['name']}: {phone}"


def report_text(card, facts, profile, fields, location):
    """The prefilled report the user copies and sends. Blanks are marked "(fill in)"."""
    fields = fields or {}
    location = location or {}
    where = location.get("name") or "(fill in)"
    if isinstance(location.get("latitude"), (int, float)) and isinstance(location.get("longitude"), (int, float)):
        where += f" ({location['latitude']:.4f}, {location['longitude']:.4f}, from the site profile)"
    lines = [f"ARGUS REPORT: {card['title']} ({card['urgency']['label']})"]
    if fields.get("ship_name"):
        lines.append(f"Ship: {fields['ship_name']}" + (f", flag {fields['flag']}" if fields.get("flag") else ""))
    elif fields.get("flag"):
        lines.append(f"Flag: {fields['flag']}")
    if fields.get("mode"):
        lines.append(f"Where: {fields['mode']}" + (f", {fields['region']}" if fields.get("region") else ""))
    elif fields.get("region"):
        lines.append(f"Region: {fields['region']}")
    if fields.get("site_type"):
        lines.append(f"Site type: {fields['site_type']}")
    lines += [
        f"Time (UTC): {facts.get('first_seen') or '(fill in)'}",
        f"Position: {where}",
        f"What Argus detected: {card['detected']}",
    ]
    if card["characteristics"]:
        lines.append("What Argus measured: " + "; ".join(f"{c['label']} {c['value']}" for c in card["characteristics"]))
    lines += [
        "Systems affected: (fill in)",
        f"Reported by: {profile['label']} team, using Argus (listens only, does not transmit)",
    ]
    return "\n".join(lines)


URGENCY_ORDER = ("log", "soon", "urgent")


def urgency(entry, fields=None, facts=None):
    """A review's urgency, raised (never lowered) where the playbook says so: for the user's
    region, or for a signal that has stayed longer than `raise_after_s`."""
    level = entry["urgency"]

    def raised(to):
        return to if URGENCY_ORDER.index(to) > URGENCY_ORDER.index(level) else level

    by_region = entry.get("raise_in_regions")
    if by_region and (fields or {}).get("region") in by_region.get("regions", []):
        level = raised(by_region["urgency"])
    by_time = entry.get("raise_after_s")
    stayed = (facts or {}).get("seen_for_s")
    if by_time and isinstance(stayed, (int, float)) and stayed > by_time["seconds"]:
        level = raised(by_time["urgency"])
    return level


def guided_walk(entry, wording, facts):
    """The "Find the device" walk, for roles the playbook names, on a live signal only.

    It reads Gabriel's live signal level (pipeline/signal_level.py): the app shows the level
    as you walk, and stronger means closer. A recording has no live level, so no walk.
    """
    walk = entry.get("guided_walk")
    if not walk or wording not in walk.get("profiles", []) or not isinstance(facts.get("level_db"), (int, float)):
        return None
    return {
        "title": walk["title"],
        "steps": list(walk["steps"]),
        "signal": {
            "frequency_hz": facts.get("center_frequency_hz"),
            "label": facts.get("signal_class") or facts.get("rule_class"),
            "level_db": facts["level_db"],
        },
    }


def text_profile(profile_id, profiles):
    """Whose playbook wording a role uses: its own, or another role's (`cards_like`)."""
    return profiles["profiles"][profile_id].get("cards_like", profile_id)


def build_card(facts, profile_id, fields=None, playbook=None, profiles=None, location=None, direction=None):
    """The review card for one flagged signal, or None if the signal is expected here.

    `direction` is GET /direction's summary (pipeline/direction.py). For a drone in a band the
    simulation reports, the playbook's distance-band and trend rules pick the first step, and
    the card says the direction, marked simulated.
    """
    playbook = playbook or load_playbook()
    profiles = profiles or lookup.load_profiles()
    which = review_id(facts)
    if which is None:
        return None
    if profile_id not in profiles["profiles"]:
        raise KeyError(f"Unknown profile {profile_id!r}.")
    entry = playbook["by_id"][which]
    level = urgency(entry, fields, facts)
    profile = profiles["profiles"][profile_id]
    wording = text_profile(profile_id, profiles)
    values = placeholders(facts)
    detected = fill(entry["detected"][wording], values)
    if which == "unauthorized_device" and looks_like_starlink(facts):
        detected += " It looks like a Starlink router."
    do_now = list(entry["do_now"][wording])
    threat = None
    if which == "unexpected_drone_link":
        threat = direction_sim.for_signal(facts.get("center_frequency_hz"), direction)
    if threat is not None:
        facts = {**facts, "direction_text": f"{direction_sim.row_text(threat)} (simulated)"}
        step = direction_sim.first_step(threat, entry.get("first_step_by_direction"))
        if step:
            do_now = [step] + do_now
    card = {
        "review_id": which,
        "signal_id": facts["id"],
        "profile": profile_id,
        "card_order": list(playbook["card_order"]),
        "title": entry.get("title_by_profile", {}).get(wording, entry["title"]),
        "urgency": {"level": level, "label": playbook["urgency_labels"][level]},
        "detected": detected,
        "do_now": do_now,
        "walk": guided_walk(entry, wording, facts),
        "characteristics": characteristics(facts, entry.get("characteristics", [])),
        "contacts": contacts(profile_id, fields, profiles),
        "report_info": list(entry.get("report_info", [])),
        "dont": list(entry.get("dont", [])),
        "why_it_matters": entry.get("why_it_matters", ""),
        "reasons": [text for text in (facts.get("reason"), facts.get("check_next") and f"Next: {facts['check_next']}") if text],
        "verdict": final_verdict(facts),
        "polished": False,
    }
    if threat is not None:
        card["direction"] = {
            "text": direction_sim.row_text(threat),
            "how_located": threat.get("how_located"),
            "uncertainty_m": threat.get("uncertainty_m"),
            "simulated": True,
        }
    card["report_text"] = report_text(card, facts, profile, fields, location)
    return card


# --- Optional polish by the local chat model ----------------------------------------------

POLISHABLE = ("detected", "report_text")
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")


def _numbers(text):
    return set(_NUMBER.findall(text))


def _polish_prompt(card, facts, profile, playbook):
    rules = "\n".join(f"- {rule}" for rule in playbook.get("llm_rules", []))
    given = {key: card[key] for key in POLISHABLE}
    return (
        "You reword two fields of a radio review card for the person reading it.\n"
        f"Rules:\n{rules}\n"
        f"- Tone: {profile.get('tone', 'Plain English.')}\n"
        "- Only reword. Keep every number, time, name and frequency exactly as written.\n"
        "- Keep every line of report_text that ends in '(fill in)'.\n"
        f"Facts: {json.dumps({key: facts[key] for key in facts if key not in ('matches',)}, default=str)}\n"
        f"Fields to reword, as JSON: {json.dumps(given)}\n"
        'Answer with JSON only: {"detected": "...", "report_text": "..."}'
    )


def _ask_model(prompt, timeout):
    from pipeline import ollama

    request = urllib.request.Request(
        f"{ollama.HOST.rstrip('/')}/api/chat",
        data=json.dumps(
            {
                "model": ollama.MODEL,
                "stream": False,
                "think": False,
                "format": "json",
                "keep_alive": -1,
                "messages": [{"role": "user", "content": prompt}],
                "options": {"temperature": 0.1, "num_predict": 600},
            }
        ).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.load(response)
    return ollama.strip_thinking((payload.get("message") or {}).get("content") or "")


def polish(card, facts, profile_id, playbook=None, profiles=None, ask=None, timeout=POLISH_TIMEOUT_S):
    """Let the chat model reword the "detected" sentence and the report; keep everything else.

    Returns a new card with `polished` true, or the card unchanged if the model is slow,
    offline, or returns anything that adds a number the card did not already have.
    """
    playbook = playbook or load_playbook()
    profiles = profiles or lookup.load_profiles()
    ask = ask or _ask_model
    profile = profiles["profiles"][profile_id]
    try:
        answer = json.loads(ask(_polish_prompt(card, facts, profile, playbook), timeout))
    except (OSError, ValueError, TimeoutError, urllib.error.URLError):
        return card
    if not isinstance(answer, dict):
        return card
    allowed = _numbers(json.dumps(card, default=str)) | _numbers(json.dumps(facts, default=str))
    reworded = {}
    for key in POLISHABLE:
        text = answer.get(key)
        if not isinstance(text, str) or not text.strip() or len(text) > 3 * len(card[key]) + 200:
            return card
        if not _numbers(text) <= allowed:
            return card  # an invented phone number, time or frequency
        if key == "report_text" and text.count("(fill in)") < card[key].count("(fill in)"):
            return card
        reworded[key] = text.strip()
    return {**card, **reworded, "polished": True}


def main():
    """Print the review card for every flagged signal in a data file."""
    path = Path(sys.argv[1] if len(sys.argv) > 1 else lookup.ROOT / "data" / "scenes" / "drone.jsonl")
    profile_id = sys.argv[2] if len(sys.argv) > 2 else "military_site_survey"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    bands, site = lookup.for_profile(profile_id)
    for row in rows:
        facts = signal_facts(row, lookup.check(row, bands, site), bands, site)
        card = build_card(facts, profile_id, location={"name": site.get("name")})
        if card:
            print(f"[{row.get('id')}] {card['urgency']['label']}: {card['title']}\n    {card['detected']}")


if __name__ == "__main__":
    main()
