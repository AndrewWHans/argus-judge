"""Plain-English actions for an operator with no RF training.

Turns a fix into: how far (a band, not a fake-precise number), whether it is
getting closer, and an ordered list of things to do. One optional action is a
guided walk: walking across the drone's direction lets the localizer cross
bearings taken from different spots, which in testing roughly halved the
distance error. It is only offered when that is sensible: the drone is
holding still, it is not close, and the location is still rough.
"""
import numpy as np

from .world import unit, wrap180

NEAR_M, FAR_M = 300, 1000
WALK_SPEED_MPS = 1.4
COMPASS = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"]
BAND_TEXT = {"near": "close (under 300 m)", "medium": "medium distance (300 m to 1 km)",
             "far": "far (over 1 km)"}


def compass(az):
    return COMPASS[int(round(az / 45)) % 8]


def nice(m):
    step = 10 if m < 200 else 50 if m < 1000 else 100
    return int(round(m / step) * step)


def trend(hist, window_s=30.0, threshold_db=2.0):
    """Is the drone getting louder (closer) or quieter, and is its bearing moving?

    hist: (time s, power dBm, bearing deg) for the local operator. Comparing the
    drone with itself cancels its unknown transmit power, so this is far more
    reliable than the distance itself."""
    if len(hist) < 20:
        return "unknown", 0.0, False
    t = np.array([h[0] for h in hist])
    p = np.array([h[1] for h in hist])
    az = np.unwrap(np.radians([h[2] for h in hist]))
    keep = t >= t[-1] - window_s
    t, p, az = t[keep], p[keep], az[keep]
    span = t[-1] - t[0]
    if span < 8:
        return "unknown", 0.0, False
    db_change = float(np.polyfit(t, p, 1)[0] * span)
    az_per_10s = float(np.degrees(np.polyfit(t, az, 1)[0]) * 10)
    tr = "closer" if db_change > threshold_db else "away" if db_change < -threshold_db else "steady"
    return tr, db_change, tr != "steady" or abs(az_per_10s) > 5


def make_guidance(track, p_op, heading, az, r, a):
    """Ordered actions for the local operator. `track.walk` remembers a guided
    walk once it has been suggested, so progress can be reported."""
    band = "near" if r < NEAR_M else "far" if r > FAR_M else "medium"
    tr, db_change, moving = trend(track.hist, threshold_db=getattr(track, "trend_threshold_db", 2.0))
    precise = a < 0.3 * r  # 2-sigma ellipse under 30% of the distance
    rel = wrap180(az - heading)
    side = "right" if rel >= 0 else "left"
    where = ("straight ahead" if abs(rel) < 10 else f"{abs(rel):.0f}° to your {side}"
             if abs(rel) <= 100 else f"behind you, to the {side}")
    report = (f"Tell your team lead: drone to the {compass(az)}, {BAND_TEXT[band]}"
              f"{', getting closer' if tr == 'closer' else ''}.")
    actions = []

    def act(kind, text, detail=None):
        actions.append({"kind": kind, "text": text, **({"detail": detail} if detail else {})})

    walk_out = None
    if tr == "closer" or band == "near":
        track.walk = None  # never send someone walking around under an approaching drone
        act("alert", "Take cover now.",
            f"A drone is {BAND_TEXT[band]}, {where}" + (", and it is getting closer." if tr == "closer" else "."))
        act("report", report)
        act("info", "Stay where you are and keep Argus running. Don't go looking for it.")
    elif tr == "away":
        act("info", "It's moving away from you.", "Its signal has been getting weaker for the last 30 seconds.")
        act("report", report)
        act("info", "Keep Argus running. It will warn you if it turns back.")
    else:
        act("report", report)
        if track.walk is None and not precise and not moving and tr == "steady":
            # Walk at right angles to the drone, picking the side that needs the smaller turn.
            opts = [((az + 90) % 360, "left"), ((az - 90) % 360, "right")]
            walk_az, keep_on = min(opts, key=lambda o: abs(wrap180(o[0] - heading)))
            target = float(np.clip(0.15 * r, 50, 300))
            track.walk = {"start": p_op.copy(), "az": walk_az, "keep_on": keep_on, "target_m": target, "done": False}
        w = track.walk
        if w is not None:
            done_m = abs(float(np.dot(p_op - w["start"], unit(w["az"]))))
            if done_m >= w["target_m"] or precise:
                w["done"] = True
            mins = max(1, round(w["target_m"] / WALK_SPEED_MPS / 60))
            walk_out = {"walk_toward": compass(w["az"]), "walk_bearing_deg": w["az"],
                        "drone_on_your": w["keep_on"], "target_m": w["target_m"], "done_m": done_m,
                        "complete": w["done"]}
            if w["done"]:
                act("info", f"Location narrowed down to about ±{nice(a)} m. You can stop walking.")
            elif done_m < 5:
                act("move", f"Optional, only if it's safe: turn so the drone is on your {w['keep_on']}, "
                            f"then walk straight for about {mins} minute{'s' if mins > 1 else ''} "
                            f"(~{nice(w['target_m'])} m).",
                    "Walking across its direction lets Argus take bearings from different spots and cross "
                    "them. That usually pins it down about twice as well. Stop and take cover if it starts "
                    "getting closer.")
            else:
                act("move", f"Keep walking with the drone on your {w['keep_on']}: "
                            f"{nice(done_m)} of about {nice(w['target_m'])} m.",
                    "Stop and take cover if it starts getting closer.")
        elif moving:
            act("info", "It's moving across your area, not toward you.")
        act("info", "Keep Argus running. It will warn you if the drone starts getting closer.")

    return {
        "distance_band": band, "distance_text": f"{'about' if precise else 'roughly'} {nice(r)} m",
        "trend": tr, "power_change_db_30s": db_change, "moving": moving,
        "precision": "good" if precise else "rough", "actions": actions, "walk": walk_out,
    }
