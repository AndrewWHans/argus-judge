"""Everything in one process: no Docker, no networking.

    python -m sim.demo              # live: results at http://localhost:8080/detections
    python -m sim.demo --score 1440 # run 1440 captures as fast as possible and print accuracy

Same backpacks and localizer as the Docker setup, just called directly.
"""
import sys
import threading
import time

import numpy as np

from .backpack import Backpack
from .config import load
from .localizer import Localizer, serve_http


def score(cfg, n):
    packs = [Backpack(cfg, k) for k in range(1, cfg.num_operators + 1)]
    loc = Localizer(cfg)
    loc.quiet = True
    start = int(1_790_000_000 // cfg.frame_interval_s)  # fixed window: same emitters every run
    rows = []
    for seq in range(start, start + n):
        for bp in packs:
            loc.on_packet(bp.capture(seq)[0])
        r = loc.latest
        if r and r["seq"] == seq:
            t = r["sim_truth"]
            rows.append((abs(t["bearing_error_deg"]), t["fix_error_m"], t["signal_strength_only_error_m"],
                         t["range_m"], r["fix"]["ellipse_major_m"],
                         sum(1 for o in loc.track.obs if o[0] == cfg.local_operator)))
    a = np.array(rows)
    emitters = int(np.ceil(n * cfg.frame_interval_s / cfg.epoch_s))
    print(f"{cfg.num_operators} operator(s), {cfg.num_antennas} antennas each: {len(a)} fixes from {n} captures, "
          f"{loc.next_tid - 1} tracks for ~{emitters} emitters")
    print(f"  bearing error: median {np.median(a[:,0]):.1f}°, 90% within {np.percentile(a[:,0],90):.1f}°")
    print(f"  signal strength alone: median position error {np.median(a[:,2]):.0f} m "
          f"({np.median(a[:,2]/a[:,3])*100:.0f}% of the distance)")
    for lo, hi, label in [(1, 1, "first capture"), (20, 30, "after ~12 s"), (200, 240, "after ~2 min")]:
        m = (a[:, 5] >= lo) & (a[:, 5] <= hi)
        if m.any():
            print(f"  {label:14s}: median error {np.median(a[m,1]):4.0f} m ({np.median(a[m,1]/a[m,3])*100:3.0f}% "
                  f"of distance), truth inside the ellipse {np.mean(a[m,1] <= a[m,4])*100:3.0f}% of the time")


def main():
    cfg = load()
    if "--score" in sys.argv:
        score(cfg, int(sys.argv[sys.argv.index("--score") + 1]))
        return
    packs = [Backpack(cfg, k) for k in range(1, cfg.num_operators + 1)]
    loc = Localizer(cfg)
    threading.Thread(target=serve_http, args=(loc, cfg.http_port), daemon=True).start()
    print(f"{cfg.num_operators} backpack(s), {cfg.num_antennas} antennas each. "
          f"Results at http://localhost:{cfg.http_port}/detections", flush=True)
    while True:
        seq = int(time.time() // cfg.frame_interval_s) + 1
        time.sleep(max(0.0, seq * cfg.frame_interval_s - time.time()))
        for bp in packs:
            loc.on_packet(bp.capture(seq)[0])


if __name__ == "__main__":
    main()
