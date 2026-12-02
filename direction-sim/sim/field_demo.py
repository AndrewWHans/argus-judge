"""A squad carrying fielded RF gear, with Argus as the interpretation layer.

    python -m sim.field_demo                  # live: Argus at http://localhost:8080
    python -m sim.field_demo --atak           # also broadcast all CoT to ATAK phones on this Wi-Fi
    python -m sim.field_demo --score 2400     # run 40 simulated minutes fast and print accuracy
    python -m sim.field_demo --ask "What should I do now?"   # one assistant answer, with phone timing

Endpoints: /picture (what the assistant reads), /detections (console shape),
/ask?q=... (assistant answer + estimated time on the soldier's phone).

Squad (env SQUAD): default "backpack,wearable,wearable,handheld". The local
operator (env LOCAL_OPERATOR, default 2) is a rifleman with only a wearable
detector and no RF training.
"""
import collections
import os
import sys
import threading
import time

import numpy as np

from . import assistant, cot
from .argus_layer import ArgusLayer, serve_http
from .config import load
from .fielded import Squad, squad_from_env

STEP_S = 1.0


def build(atak=False):
    cfg = load()
    squad = Squad(cfg, squad_from_env())
    mc = cot.Multicast() if atak else None
    layer = ArgusLayer(local_idx=int(os.environ.get("LOCAL_OPERATOR", 2)), publish=mc)
    return cfg, squad, layer, mc


def tick(squad, layer, t, mc=None):
    events, truth = squad.step(t)
    for xml in events:
        layer.ingest(xml)
        if mc:
            mc.send(xml)
    return layer.update(t), truth


def score(n):
    cfg, squad, layer, _ = build()
    start = 1_790_000_000.0
    loc = layer.local_idx
    rows, methods = [], collections.Counter()
    g = collections.Counter()
    for k in range(n):
        t = start + k * STEP_S
        pic, truth = tick(squad, layer, t)
        em = truth["em"]
        tr_local = truth["members"][loc]
        far_hover = em.motion == "hover" and tr_local["range_m"] > 500
        approach_close = em.motion == "approach" and tr_local["range_m"] < 1000
        if not pic["threats"]:
            methods["not detected"] += 1
            continue
        th = pic["threats"][0]
        methods[th["method"]] += 1
        cover = any(a["kind"] == "alert" for a in th["actions"])
        if far_hover:
            g["far hover"] += 1
            g["far hover: take cover"] += cover and th["method"] != "presence"
        if approach_close:
            g["approach <1 km"] += 1
            g["approach <1 km: take cover"] += cover
        if th["position"] is not None:
            lp = squad.cfg  # local operator's true position
            from .world import operator_pose
            p, _ = operator_pose(squad.cfg, loc, t)
            est = p + np.array([th["position"]["east_m"], th["position"]["north_m"]])
            err = float(np.linalg.norm(est - em.pos))
            rows.append((th["method"], err, tr_local["range_m"]))
    total = sum(methods.values())
    print(f"Squad: {', '.join(m.kit for m in squad.members)} (you are #{loc}, {squad.members[loc - 1].kit} only)")
    print(f"{n} s simulated, {int(n / cfg.epoch_s)} drones\n")
    print("How Argus located the drone, share of time:")
    for k in ("decoded", "crossed", "one_bearing", "presence", "not detected"):
        if methods[k]:
            errs = [r[1] for r in rows if r[0] == k]
            rngs = [r[2] for r in rows if r[0] == k]
            extra = (f"  median error {np.median(errs):4.0f} m ({np.median(np.array(errs) / np.array(rngs)) * 100:.0f}% of distance)"
                     if errs else "")
            print(f"  {k:13s} {methods[k] / total * 100:5.1f}%{extra}")
    print("\nGuidance:")
    print(f"  'take cover' when a drone is flying at you inside 1 km: "
          f"{g['approach <1 km: take cover'] / max(g['approach <1 km'], 1) * 100:.0f}%")
    print(f"  false 'take cover' for a far hovering drone (with a direction): "
          f"{g['far hover: take cover'] / max(g['far hover'], 1) * 100:.0f}%")
    key, backend, free = assistant.choose_model()
    print(f"\nAssistant on the phone: {assistant.MODELS[key]['name']} ({backend.upper()}), "
          f"{free:.0f} MB free beside ATAK on a {assistant.PHONE['name']}")


def ask(q):
    cfg, squad, layer, _ = build()
    start = 1_790_000_000.0
    for k in range(int(os.environ.get("ASK_AT_S", 90))):  # let the picture build up first
        pic, _ = tick(squad, layer, start + k * STEP_S)
    print(assistant.answer(q, pic) | {"picture": pic})


def main():
    if "--score" in sys.argv:
        score(int(sys.argv[sys.argv.index("--score") + 1]))
        return
    if "--ask" in sys.argv:
        import json
        print(json.dumps(ask_json(sys.argv[sys.argv.index("--ask") + 1]), indent=2, default=str))
        return
    cfg, squad, layer, mc = build(atak="--atak" in sys.argv)
    threading.Thread(target=serve_http, args=(layer, cfg.http_port), daemon=True).start()
    key, backend, free = assistant.choose_model()
    print(f"Squad: {', '.join(m.callsign + ' ' + m.kit for m in squad.members)}. You are "
          f"{squad.members[layer.local_idx - 1].callsign}.")
    print(f"Assistant: {assistant.MODELS[key]['name']} on a {assistant.PHONE['name']} ({free:.0f} MB free).")
    print(f"Argus at http://localhost:{cfg.http_port}/picture  /detections  /ask?q=..."
          + ("  | broadcasting CoT to 239.2.3.1:6969 for ATAK" if mc else ""), flush=True)
    while True:
        t = time.time()
        pic, _ = tick(squad, layer, t, mc)
        if pic["threats"]:
            th = pic["threats"][0]
            print(f"{time.strftime('%H:%M:%S')} {th['protocol']} {th['band']} | {th['direction']}, "
                  f"{th['distance_text']} | {th['how_located']} | {th['trend']} | "
                  f"{th['actions'][0]['text']}", flush=True)
        time.sleep(max(0.0, STEP_S - (time.time() - t)))


def ask_json(q):
    cfg, squad, layer, _ = build()
    start = 1_790_000_000.0
    pic = None
    for k in range(int(os.environ.get("ASK_AT_S", 90))):
        pic, _ = tick(squad, layer, start + k * STEP_S)
    return {"question": q, **assistant.answer(q, pic), "picture": pic}


if __name__ == "__main__":
    main()
