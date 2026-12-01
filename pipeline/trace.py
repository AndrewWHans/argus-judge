"""The pipeline trace: what each stage found for one signal, for the Scan page's pipeline view.

Seven stages, in order: listen, detect, measure, classify, check_site, decide, act. Each
holds the real intermediate result for the signal, or null values where this data has no
measurement (the demo scenes have no sample rate or class probabilities, for example).

Today the trace is built from a scene's rows after the fact (GET/POST /scene). A live
capture can emit the same JSON per signal as each stage finishes; the frontend
(frontend/lib/pipeline-trace.ts) reads only this shape:

    {"id": str, "frequency_hz": float, "stages": {stage: {...} for stage in STAGES}}
"""

from pipeline import review

STAGES = ("listen", "detect", "measure", "classify", "check_site", "decide", "act")
TOP_CLASSES = 3

# Coarse radio band names, by upper edge in Hz (as Laya's questions name them).
_COARSE = ((300e6, "VHF"), (3e9, "UHF"), (30e9, "SHF"))


def coarse_band(hertz):
    for edge, name in _COARSE:
        if hertz < edge:
            return name
    return "EHF"


def _top(probs):
    if not isinstance(probs, dict):
        return []
    ranked = sorted(((str(name), float(p)) for name, p in probs.items() if isinstance(p, (int, float))),
                    key=lambda item: -item[1])
    return [{"label": name, "p": round(p, 4)} for name, p in ranked[:TOP_CLASSES]]


def signal_trace(observation, facts, card=None):
    """The seven stage results for one signal. `facts` is review.signal_facts (or jamming_facts)."""
    hertz = facts.get("center_frequency_hz") or observation.get("center_frequency_hz")
    which = review.review_id(facts)
    classified = facts.get("class_source") != "placeholder" and facts.get("signal_class") is not None
    return {
        "id": facts["id"],
        "frequency_hz": hertz,
        "stages": {
            "listen": {
                "frequency_hz": hertz,
                "range": facts.get("range"),
                "band_name": facts.get("band_name"),
                "coarse_band": coarse_band(hertz) if hertz else None,
                "sample_rate_hz": observation.get("sample_rate_hz"),
            },
            "detect": {
                "burst": True,
                "snr_db": observation.get("snr_db"),
                "noise_rise_db": facts.get("noise_rise_db"),
                "source": observation.get("source"),
            },
            "measure": {
                key: facts.get(key)
                for key in ("bandwidth_hz", "duty_cycle", "hopping", "pulse_interval_s", "burst_duration_s")
            },
            "classify": {
                "label": facts.get("signal_class"),
                "confidence": facts.get("class_confidence"),
                # "model": the signal classifier; "placeholder": a sample class chosen by band.
                "source": "model" if classified else ("placeholder" if facts.get("signal_class") else None),
                "top": _top(observation.get("class_probs")),
                # The classifier's own calibrated threshold is not on the row; this is Argus's "not sure" line.
                "threshold": review.LOW_CONFIDENCE,
            },
            "check_site": {
                "group": facts["group"],
                "title": facts.get("title"),
                "reason": facts.get("reason"),
                # Andrew's judge (PR #12) is not on main yet; a row from it would carry this.
                "judge": facts.get("judge"),
            },
            "decide": {
                "verdict": review.final_verdict(facts),
                # Until the combined verdict lands, the site check decides alone.
                "combined": facts.get("combined"),
                "review_id": which,
                "review_title": card["title"] if card else None,
                "urgency": card["urgency"] if card else None,
            },
            # No card for a signal that is expected here.
            "act": {"card": card},
        },
    }
