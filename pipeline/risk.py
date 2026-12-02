"""The scan as risk levels: what the report, the scan log and Package for HQ show.

Every signal gets one level from its review card's urgency (review_playbook.json):
Act now, Check soon, Log it, or Normal here for a signal the site check expects. The
colour bar, the level counts and the "Browse by type" tiles all count these same levels,
so they always agree.

Act now and Check soon list one row per group of identical signals (same review and the
same site-check title), ordered by PRIORITY. Log it is one grouped row; Normal here one
line of kinds. The scan log is a list of sentences, each an i18n key with values, tied
to the signal whose result it reports, so the Scan page can show it as the scan plays.
"""

from pipeline import lookup, review
from pipeline.lookup import EXPECTED

URGENT, SOON, LOG, NORMAL = "urgent", "soon", "log", "normal"
LEVELS = (URGENT, SOON, LOG, NORMAL)

# Order of rows within a level. "restricted" is a signal on the site's restricted list.
PRIORITY = (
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

# Row names when several identical signals are grouped (singular is the playbook title).
PLURAL_TITLES = {
    "gnss_band_signal": "Signals in the GPS band",
    "distress_beacon": "Possible distress beacons",
    "unexpected_drone_link": "Possible drone links",
    "ais_band_anomaly": "Unusual activity on the AIS channels",
    "protected_band_activity": "Unexpected signals in a safety band",
    "layers_disagree": "Checks disagree",
    "low_confidence": "Signals Argus is not sure about",
    "unknown_signal": "Unknown signals",
    "possible_jamming": "Possible jamming",
    "unauthorized_device": "Devices not on the list",
}


def _unit(hertz):
    for unit, size in (("GHz", 1e9), ("MHz", 1e6), ("kHz", 1e3)):
        if hertz >= size:
            return f"{hertz / size:.4g}", unit
    return f"{hertz:g}", "Hz"


def join_words(items):
    """'a', 'a and b', 'a, b and c'."""
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def frequencies(values):
    """'5.78 and 5.92 GHz', or '433 MHz and 2.44 GHz' when the units differ."""
    parts = [_unit(value) for value in sorted(value for value in values if value)]
    if not parts:
        return ""
    if len({unit for _, unit in parts}) == 1:
        return f"{join_words(number for number, _ in parts)} {parts[0][1]}"
    return join_words(f"{number} {unit}" for number, unit in parts)


def _priority(entry):
    key = "restricted" if entry["title"] == "On the restricted list" else entry["review_id"]
    return PRIORITY.index(key) if key in PRIORITY else len(PRIORITY)


def classify(facts_list, profile=None, fields=None, playbook=None, profiles=None):
    """One entry per signal (and the jamming assessment): its level and its card's opening."""
    playbook = playbook or review.load_playbook()
    profiles = profiles or lookup.load_profiles()
    profile = profile if profile in profiles["profiles"] else "military_site_survey"
    entries = []
    for index, facts in enumerate(facts_list):
        card = review.build_card(facts, profile, fields, playbook, profiles)
        entries.append(
            {
                "index": index,
                "id": facts["id"],
                "kind": facts.get("kind") or lookup.MYSTERY,
                "title": facts.get("title") or "",
                "group": facts["group"],
                "frequency_hz": facts.get("center_frequency_hz"),
                "range": facts.get("range"),
                "level": card["urgency"]["level"] if card else NORMAL,
                "review_id": card["review_id"] if card else None,
                "card": card,
                "facts": facts,
            }
        )
    return entries


def _covered(entry, bands):
    """True if a signal sits inside one of the band-wide entries (a jamming assessment)."""
    hertz = entry["frequency_hz"] or 0
    return any(
        abs(hertz - band["frequency_hz"]) <= (band["facts"].get("bandwidth_hz") or 0) / 2 for band in bands
    )


def _where(entries):
    """Where a group is: band-wide ranges, then the frequencies of signals outside them."""
    bands = [entry for entry in entries if entry["range"]]
    loose = [entry["frequency_hz"] for entry in entries if not entry["range"] and not _covered(entry, bands)]
    parts = [entry["range"] for entry in bands] + ([frequencies(loose)] if loose else [])
    return join_words(parts)


def _nearest(group):
    """The closest rough distance in a group ("About 3 m"), from signal strength; None without one."""
    found = [(entry["facts"].get("level_db"), review.distance_text(entry["facts"])) for entry in group]
    found = [(level, text) for level, text in found if text]
    if not found:
        return None
    # The strongest signal is the closest; without a level, keep the first.
    return max(found, key=lambda item: item[0] if isinstance(item[0], (int, float)) else float("-inf"))[1]


def _row(group, playbook):
    first = group[0]
    card = first["card"]
    where = _where(group)
    plural = PLURAL_TITLES.get(first["review_id"], card["title"])
    if first["review_id"] == "unauthorized_device":
        plural = card["title"]  # "Not on the ship's list" reads the same for one or many
    name = card["title"] if len(group) == 1 else plural
    entry = playbook["by_id"][first["review_id"]]
    profile = review.text_profile(card["profile"], lookup.load_profiles())
    values = review.placeholders(first["facts"])
    if len(group) > 1:
        values["frequency"] = where or None
    if not where:
        title = name
    elif any(entry["range"] for entry in group):
        title = f"{name} across {where}"
    else:
        title = f"{name} at {where}"
    rank = _priority(first)
    return {
        "review_id": first["review_id"],
        "level": first["level"],
        "title": title,
        "line": review.fill(entry["detected"][profile], values),
        "first_step": card["do_now"][0] if card["do_now"] else "",
        "distance": _nearest(group),
        "signals": [entry["id"] for entry in group],
        # The full card opened under "Next steps" is this signal's.
        "card_signal": first["id"],
        "priority": PRIORITY[rank] if rank < len(PRIORITY) else first["review_id"],
    }


def _item(entry):
    card = entry["card"]
    return {
        "id": entry["id"],
        "title": entry["title"],
        "kind": entry["kind"],
        "frequency_hz": entry["frequency_hz"],
        "range": entry["range"],
        "line": card["detected"] if card else entry["facts"].get("reason", ""),
        "distance": review.distance_text(entry["facts"]),
    }


def rows(entries, playbook=None):
    """Act now and Check soon rows: identical signals grouped, then ordered by PRIORITY."""
    playbook = playbook or review.load_playbook()
    found = {URGENT: [], SOON: []}
    for level in found:
        groups = {}
        for entry in entries:
            if entry["level"] == level:
                # Signals with the same review are identical to the reader: one row, one card.
                key = (entry["review_id"], "restricted" if _priority(entry) == PRIORITY.index("restricted") else "")
                groups.setdefault(key, []).append(entry)
        for group in groups.values():
            # A band-wide assessment leads its group, so the row and its card describe the band.
            group.sort(key=lambda entry: (not entry["range"], entry["frequency_hz"] or 0))
        ordered = sorted(
            groups.values(),
            key=lambda group: (_priority(group[0]), min(entry["frequency_hz"] or 0 for entry in group)),
        )
        found[level] = [_row(group, playbook) for group in ordered]
    return found


def tiles(entries):
    """Browse by type: per kind, its worst level and how many of its signals are at that level."""
    kinds = {}
    for entry in entries:
        tile = kinds.setdefault(entry["kind"], {"kind": entry["kind"], "count": 0, "levels": {}})
        tile["count"] += 1
        tile["levels"][entry["level"]] = tile["levels"].get(entry["level"], 0) + 1
    found = []
    for tile in kinds.values():
        worst = min(tile["levels"], key=LEVELS.index)
        found.append({"kind": tile["kind"], "count": tile["count"], "level": worst, "at_level": tile["levels"][worst]})
    return sorted(found, key=lambda tile: (LEVELS.index(tile["level"]), -tile["at_level"], -tile["count"]))


def _most_common_kind(entries):
    counts = {}
    for entry in entries:
        counts[entry["kind"]] = counts.get(entry["kind"], 0) + 1
    kind = max(counts, key=lambda name: (counts[name], name != lookup.MYSTERY))
    return kind, counts[kind]


def scan_log(entries, found_rows, counts, site_name):
    """The scan log: sentences from the real results, each tied to the signal it reports.

    `signal` is the index of the entry whose result the sentence reports (the Scan page
    shows it once that signal is through the pipeline); -1 is the start, len(entries) the end.
    """
    signals = [entry for entry in entries if not entry["facts"].get("jamming")]
    total = len(entries)
    log = [{"key": "log.start", "vars": {"site": site_name}, "signal": -1}]
    if signals:
        log.append(
            {
                "key": "log.bursts.one" if len(signals) == 1 else "log.bursts.other",
                "vars": {"n": len(signals), "low": frequencies([min(e["frequency_hz"] for e in signals)]),
                         "high": frequencies([max(e["frequency_hz"] for e in signals)])},
                "signal": 0,
            }
        )
        kind, many = _most_common_kind(signals)
        if len(signals) > 1:
            log.append(
                {
                    "key": "log.most",
                    "vars": {"kind": kind, "k": many, "n": len(signals)},
                    "signal": min(len(signals) - 1, len(signals) // 2),
                }
            )
    by_id = {entry["id"]: entry for entry in entries}
    for level in (URGENT, SOON):
        for row in found_rows[level]:
            group = [by_id[signal] for signal in row["signals"]]
            first = group[0]
            at = max(entry["index"] for entry in group)
            where = _where(group)
            facts = first["facts"]
            if row["review_id"] == "possible_jamming" and first["range"]:
                rise = facts.get("noise_rise_db")
                key, values = ("log.jamming", {"db": f"{rise:g}", "range": where}) if rise else ("log.jammingWide", {"range": where})
            elif row["review_id"] == "possible_jamming":
                key, values = "log.jammingSignal", {"freq": where}
            elif row["review_id"] == "gnss_band_signal":
                key, values = "log.gps", {"freq": where}
            elif row["review_id"] == "distress_beacon":
                key, values = "log.beacon", {"freq": where}
            elif row["review_id"] == "unauthorized_device":
                kinds = sorted({review.DEVICE_LABELS[review.device_kind(e["facts"])] for e in group})
                key, values = "log.unauthorized", {"device": " / ".join(kinds), "freq": where}
            elif row["review_id"] == "unexpected_drone_link":
                confidences = [e["facts"].get("class_confidence") for e in group if e["facts"].get("class_source") != "placeholder"]
                confidences = [value for value in confidences if isinstance(value, (int, float))]
                if confidences:
                    key, values = "log.droneSure", {"freq": where, "p": f"{max(confidences) * 100:.0f}%"}
                else:
                    key, values = "log.drone", {"freq": where}
            else:
                key, values = "log.notable", {"title": row["title"], "level": level}
            log.append({"key": key, "vars": values, "signal": at})
    # The cautious rule: a verdict made stricter than the site check alone would give.
    for entry in entries:
        where = _where([entry])
        if entry["title"] == "Possible drone" and entry["facts"].get("hopping") is not False:
            log.append({"key": "log.remoteId", "vars": {"freq": where}, "signal": entry["index"]})
        elif entry["group"] == lookup.UNKNOWN and entry["level"] in (URGENT, SOON):
            log.append({"key": "log.cautious", "vars": {"freq": where, "level": entry["level"]}, "signal": entry["index"]})
    if counts[LOG]:
        log.append(
            {
                "key": "log.unplaced.one" if counts[LOG] == 1 else "log.unplaced.other",
                "vars": {"n": counts[LOG]},
                "signal": max(entry["index"] for entry in entries if entry["level"] == LOG),
            }
        )
    log.append(
        {
            "key": "log.done",
            "vars": {"act": counts[URGENT], "soon": counts[SOON], "log": counts[LOG], "normal": counts[NORMAL]},
            "signal": total,
        }
    )
    # Chronological: by the signal each sentence reports, keeping the order above within one signal.
    return sorted(log, key=lambda event: event["signal"])


def summarize(facts_list, profile=None, fields=None, site_name="this site", playbook=None, profiles=None):
    """The risk summary of a scan (see the module docstring)."""
    playbook = playbook or review.load_playbook()
    entries = classify(facts_list, profile, fields, playbook, profiles)
    counts = {level: sum(entry["level"] == level for entry in entries) for level in LEVELS}
    found_rows = rows(entries, playbook)
    logged = [entry for entry in entries if entry["level"] == LOG]
    normal = [entry for entry in entries if entry["level"] == NORMAL]
    normal_kinds = {}
    for entry in normal:
        normal_kinds[entry["kind"]] = normal_kinds.get(entry["kind"], 0) + 1
    return {
        "levels": [{"level": level, "count": counts[level]} for level in LEVELS],
        "rows": found_rows,
        "log_group": {"count": len(logged), "signals": [_item(entry) for entry in logged]},
        "normal": {
            "count": len(normal),
            "kinds": [{"kind": kind, "count": n} for kind, n in sorted(normal_kinds.items(), key=lambda item: -item[1])],
            "signals": [_item(entry) for entry in normal],
        },
        # Every signal in scan order, with its level: the Scan page's Heard so far and the tiles' dots.
        "signals": [
            {
                "id": entry["id"],
                "kind": entry["kind"],
                "title": entry["title"],
                "level": entry["level"],
                "frequency_hz": entry["frequency_hz"],
                "range": entry["range"],
                "distance": review.distance_text(entry["facts"]),
            }
            for entry in entries
        ],
        "tiles": tiles(entries),
        "steps": {
            "detected": sum(not entry["facts"].get("jamming") for entry in entries),
            "named": sum(entry["kind"] not in (lookup.MYSTERY, "Jamming") for entry in entries),
            "cards": sum(entry["card"] is not None for entry in entries),
        },
        "log": scan_log(entries, found_rows, counts, site_name),
    }


def context_lines(summary):
    """The risk summary in a few lines for the chat model: the same order the Overview shows."""
    counts = {entry["level"]: entry["count"] for entry in summary["levels"]}
    lines = [
        "Risk summary, as the Overview shows it (from the playbook urgency): "
        f"{counts[URGENT]} act now, {counts[SOON]} check soon, {counts[LOG]} to log, {counts[NORMAL]} normal here."
    ]
    for level, words in ((URGENT, "Act now"), (SOON, "Check soon")):
        for row in summary["rows"][level]:
            near = f" ({row['distance']}, rough, from signal strength; no direction)" if row.get("distance") else ""
            lines.append(f"- {words}: {row['title']}{near}. First step: {row['first_step']}")
    return "\n".join(lines)
