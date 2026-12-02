"""Turns every backpack's antenna readings into one position for the emitter.

For each capture (same `seq`) and each backpack:
  1. Find the signal in the spectrum; measure its frequency and width.
  2. Signal strength on each of the 4 antennas, in dBm:
         dBm = dBFS - (LNA + VGA gain) - CAL_DB
     CAL_DB comes from a one-time calibration of your HackRF (see README).
  3. Bearing: fit the antennas' known beam patterns to those 4 readings over
     360°. The loudest antenna gives the rough direction; how much louder it is
     than its neighbour gives the fine direction.
  4. Rough range: the classifier says what kind of transmitter it is, the
     catalog says how loud that kind transmits, path loss turns the difference
     into distance.
Then, across everything heard so far from this emitter:
  5. Cross the bearings: from teammates (different spots at the same moment)
     and from each operator's own walk. Fuse them with the range estimates.
  6. Report the emitter relative to the local operator: (0, 0), +east, +north.

HTTP (HTTP_PORT): /detections (field-console shape), /debug (everything + truth).
"""
import json
import socket
import struct
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

from .config import Config, load
from .emitters import guess_profile
from .guidance import make_guidance, trend
from .world import pattern_db, range_from_path_loss, unit, wrap180

GRID = np.arange(0.0, 360.0, 0.5)
FACES = ["front", "right", "back", "left"]


def parse(data: bytes):
    (hl,) = struct.unpack("!I", data[:4])
    h = json.loads(data[4:4 + hl])
    raw = np.frombuffer(data[4 + hl:], dtype=np.int8).astype(float) / 127
    iq = (raw[0::2] + 1j * raw[1::2]).reshape(len(h["ports"]), h["n"])
    return h, iq


def analyze(cfg: Config, h: dict, iq: np.ndarray):
    """Frequency, per-antenna power and bearing from one backpack's capture."""
    n, fs, tuned = h["n"], h["fs_hz"], h["tuned_hz"]
    if max(p["clipped_fraction"] for p in h["ports"]) > 0.005:
        return None  # clipped: power readings are wrong until the AGC settles
    freqs = np.fft.fftfreq(n, 1 / fs)
    P = np.abs(np.fft.fft(iq, axis=1)) ** 2
    # Per-bin noise per antenna. A video link can fill half the capture, so use
    # the 10th percentile (0.105 x the mean for noise-only bins), not the median.
    noise = np.maximum(np.percentile(P, 10, axis=1) / 0.1054, 1e-12)

    # Detection: average each antenna's spectrum over 128 neighbouring bins
    # (~600 kHz), so a wide signal at or below the noise floor still stands out.
    # Any antenna hearing it counts.
    norm = P / noise[:, None]
    ker = np.ones(128) / 128
    sm = np.max([np.convolve(np.concatenate([r[-64:], r, r[:64]]), ker, "same")[64:-64] for r in norm], axis=0)
    sig = sm > 10 ** (cfg.detect_threshold_db / 10)
    nsig = int(sig.sum())
    if nsig < 3:
        return None
    w = np.maximum(P[:, sig].sum(0) - noise.sum(), 0)
    f_em = tuned + float(np.sum(w * freqs[sig]) / max(np.sum(w), 1e-30))
    bw = nsig * fs / n

    # Signal strength per antenna in dBm, and how precisely it was measured.
    p_sig = np.maximum(P[:, sig].sum(1) - nsig * noise, 1e-20) / n ** 2
    p_noise = nsig * noise / n ** 2
    snr = p_sig / p_noise
    gains = np.array([p["lna_db"] + p["vga_db"] for p in h["ports"]])
    dbm = 10 * np.log10(p_sig) - gains - cfg.cal_db
    noise_dbm = 10 * np.log10(p_noise) - gains - cfg.cal_db
    bore = np.array([p["boresight_deg"] for p in h["ports"]])
    meas_db = 4.34 * np.sqrt((2 / snr + 1 / snr ** 2) / nsig)  # std of each reading, dB
    heard = snr / np.sqrt((2 * snr + 1) / nsig) > 3            # clearly above the noise
    if not heard.any():
        return None

    # Bearing: weighted fit of the beam patterns over 360°. Antennas that heard
    # nothing still constrain it: the answer must not predict a signal they missed.
    G = pattern_db(cfg, GRID[:, None] - bore[None, :])
    wgt = 1 / (meas_db[heard] ** 2 + cfg.pattern_error_db ** 2 + 0.8 ** 2)
    offs = np.sum(wgt * (dbm[None, heard] - G[:, heard]), axis=1) / wgt.sum()  # power at a 0 dBi antenna
    chi2 = np.sum(wgt * (dbm[None, heard] - G[:, heard] - offs[:, None]) ** 2, axis=1)
    if (~heard).any():
        chi2 += np.sum(np.maximum(offs[:, None] + G[:, ~heard] - (noise_dbm[None, ~heard] + 3), 0) ** 2, axis=1)
    # Turn the fit into bearings. With a weak drone only one antenna may hear it,
    # so every direction inside that antenna's beam fits about equally well: take
    # the likelihood-weighted centre of each well-fitting region, and its spread
    # as the uncertainty, rather than an arbitrary edge of a flat region.
    red = max(chi2.min() / max(heard.sum() - 2, 1), 1.0)
    like = np.exp(-(chi2 - chi2.min()) / (2 * red))
    inside = like > 0.1
    if inside.all():
        return None  # no directional information at all
    start = int(np.argmin(inside))  # walk the circle from a point outside every region
    regions, cur = [], []
    for k in range(GRID.size):
        i = (start + k) % GRID.size
        if inside[i]:
            cur.append(i)
        elif cur:
            regions.append(cur)
            cur = []
    if cur:
        regions.append(cur)
    modes = []
    for reg in regions:
        w_r = like[reg]
        ang = np.radians(GRID[reg])
        mean = np.degrees(np.arctan2(np.sum(w_r * np.sin(ang)), np.sum(w_r * np.cos(ang)))) % 360
        spread = np.sqrt(np.sum(w_r * wrap180(GRID[reg] - mean) ** 2) / np.sum(w_r))
        modes.append((float(np.sum(w_r)), float(mean), float(max(spread, 0.5))))
    modes.sort(reverse=True)
    cands = [m_[1] for m_ in modes]
    sigma = modes[0][2]
    p_iso = float(offs[int(np.argmin(np.abs(wrap180(GRID - cands[0]))))])

    order = np.argsort(-dbm)
    return {
        "freq_hz": f_em, "bandwidth_hz": bw, "candidates_deg": cands,
        "sigma_random_deg": min(sigma, 45.0), "p_iso_dbm": p_iso,
        "per_antenna": [{"face": FACES[i] if len(bore) == 4 else f"antenna {i+1}",
                         "boresight_deg": float(bore[i]), "dbm": float(dbm[i]),
                         "snr_db": float(10 * np.log10(snr[i])), "gain_db": int(gains[i])}
                        for i in range(len(bore))],
        "loudest": [int(i) for i in order[:2]],
    }


def ellipse(cov, k=2.0):
    vals, vecs = np.linalg.eigh(cov)
    vals = np.maximum(vals, 0)
    major = vecs[:, 1]
    return float(k * np.sqrt(vals[1])), float(k * np.sqrt(vals[0])), float(np.arctan2(major[1], major[0]))


class Track:
    """Everything heard from one emitter, by every operator."""

    def __init__(self, tid, freq_hz, bw_hz):
        self.id, self.freq_hz, self.bw_hz = tid, freq_hz, bw_hz
        self.obs = []      # (operator, position, bearing unit vector, random sigma rad)
        self.p_iso = {}    # operator -> recent power readings
        self.last_az = {}  # operator -> last bearing
        self.x = None
        self.hist = []     # (time, power, bearing) for the local operator: trend
        self.walk = None   # guided walk, once suggested

    def baseline_m(self, op):
        ps = np.array([o[1] for o in self.obs if o[0] == op])
        return float(np.max(np.linalg.norm(ps - ps[0], axis=1))) if len(ps) > 1 else 0.0

    def predicted_az(self, op, p_op):
        if self.x is None or len(self.obs) < 10:
            return None
        d = self.x - p_op
        if op in self.last_az and np.dot(d, unit(self.last_az[op])) <= 0:
            return None  # estimate is behind this operator's bearing: don't trust it
        return float(np.degrees(np.arctan2(d[0], d[1])) % 360)

    def check(self, freq_hz, bearings):
        """Is this the same emitter, and which operators' bearings look sane?
        A one-off bad bearing is dropped, not treated as a new emitter."""
        if abs(freq_hz - self.freq_hz) > 0.5 * max(self.bw_hz, 2e6):
            return False, set()
        ok, judged = set(), 0
        for op, (p, az) in bearings.items():
            ref = self.predicted_az(op, p)
            ref = self.last_az.get(op) if ref is None else ref
            if ref is None or abs(wrap180(az - ref)) <= 25:
                ok.add(op)
            if ref is not None:
                judged += 1
        return (len(ok) > 0 or judged == 0), ok

    def add(self, op, p, az, sigma_rad, p_iso, t):
        self.obs = (self.obs + [(op, p, unit(az), sigma_rad, t)])[-800:]
        self.p_iso[op] = (self.p_iso.get(op, []) + [p_iso])[-10:]  # average out fading
        self.last_az[op] = az

    def fuse(self, priors, bias_rad, since=None):
        """Cross every bearing line, with the signal-strength fixes as priors.

        Part of each operator's bearing error is shared by all their bearings to
        this emitter (antenna imperfections), so it does not average away.
        Spreading it over that operator's n bearings keeps a short walk from
        looking more certain than it is. A teammate's antennas have their own,
        independent error, which is why crossing with a teammate works so well."""
        obs = [o for o in self.obs if since is None or o[4] >= since]  # a moving drone: recent only
        counts = {}
        for o in obs:
            counts[o[0]] = counts.get(o[0], 0) + 1
        A0 = sum(np.linalg.inv(c) for _, c in priors)
        b0 = sum(np.linalg.inv(c) @ x for x, c in priors)
        x = np.linalg.solve(A0, b0)
        for _ in range(2):
            A, b = A0.copy(), b0.copy()
            for op, p, u, s, _ in obs:
                r = max(np.linalg.norm(x - p), 10.0)
                M = (np.eye(2) - np.outer(u, u)) / (r ** 2 * (s ** 2 + counts[op] * bias_rad ** 2))
                A += M
                b += M @ p
            cov = np.linalg.inv(A)
            x = cov @ b
        return x, cov


class Localizer:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.pending = {}
        self.track = None
        self.next_tid = 1
        self.lock = threading.Lock()
        self.latest = None
        self.quiet = False
        self.disagree = 0  # captures in a row that don't fit the current track

    def on_packet(self, data: bytes):
        h, iq = parse(data)
        seq = h["seq"]
        self.pending.setdefault(seq, {})[h["op_id"]] = (h, iq)
        if len(self.pending[seq]) >= h["num_operators"]:
            self.process(self.pending.pop(seq))
        for s in sorted(s for s in self.pending if s <= seq - 2):  # a teammate's packet got lost
            self.process(self.pending.pop(s))

    def _range_fix(self, op_pos, az, p_iso, freq_hz, prof, eirp, sigma_rad):
        """Signal strength -> distance along the bearing, as a point + covariance."""
        cfg = self.cfg
        h_up = max(cfg.assumed_altitude_m - 1.5, 0)
        slant = range_from_path_loss(eirp - p_iso, freq_hz, cfg.assumed_path_loss_exp)
        for _ in range(2):  # the antennas are weaker toward something above them
            el = np.degrees(np.arctan2(h_up, np.sqrt(max(slant ** 2 - h_up ** 2, 1))))
            slant = range_from_path_loss(eirp - (p_iso + min(12 * (el / 70) ** 2, 20)), freq_hz,
                                         cfg.assumed_path_loss_exp)
        r = float(np.sqrt(max(slant ** 2 - h_up ** 2, (0.3 * slant) ** 2)))
        # Range uncertainty: terrain 3 dB, unknown power setting, calibration and fading ~1 dB each.
        sigma_db = np.sqrt(3.0 ** 2 + (prof.eirp_spread_db / np.sqrt(12)) ** 2 + 1.0 + 1.0)
        f = 10 ** (sigma_db / (10 * cfg.assumed_path_loss_exp))
        u = unit(az)
        v = np.array([-u[1], u[0]])
        cov = (r * (f - 1)) ** 2 * np.outer(u, u) + (r * sigma_rad) ** 2 * np.outer(v, v)
        return op_pos + u * r, cov, r

    def process(self, packs):
        cfg = self.cfg
        meas = {}
        for op, (h, iq) in packs.items():
            m = analyze(cfg, h, iq)
            if m is not None:
                nav = h["nav"]
                meas[op] = (h, m, np.array([nav["east_m"], nav["north_m"]]), nav["heading_deg"])
        if cfg.local_operator not in meas:
            return
        freq = float(np.median([v[1]["freq_hz"] for v in meas.values()]))
        bw = float(np.median([v[1]["bandwidth_hz"] for v in meas.values()]))

        def pick(op, m, p):  # choose among equally good bearings using the track
            az = m["candidates_deg"][0]
            pred = self.track.predicted_az(op, p) if self.track else None
            if pred is not None:
                near = min(m["candidates_deg"], key=lambda c: abs(wrap180(c - pred)))
                if abs(wrap180(near - pred)) < 25:
                    az = near
            return az

        tr0 = self.track
        if tr0 is not None and abs(freq - tr0.freq_hz) <= max(tr0.bw_hz, bw, 2e6) \
                and not 0.5 < bw / tr0.bw_hz < 2:
            return  # caught only part of a weak signal: power and frequency would be wrong, skip it
        bearings = {op: (p, pick(op, m, p)) for op, (h, m, p, hd) in meas.items()}
        same, ok = self.track.check(freq, bearings) if self.track else (False, set())
        lp_iso = meas[cfg.local_operator][1]["p_iso_dbm"]
        if same and cfg.local_operator in self.track.p_iso and abs(lp_iso - np.mean(self.track.p_iso[cfg.local_operator])) > 12:
            same = False  # same frequency but a very different level: a new emitter
        if same:
            self.disagree = 0
        elif self.track is not None and self.disagree < 2:
            self.disagree += 1
            return  # wait for 3 disagreeing captures in a row before believing it's a new emitter
        if not same:
            self.disagree = 0
            self.track = Track(self.next_tid, freq, bw)
            self.next_tid += 1
            ok = set(bearings)
        tr = self.track
        tr.freq_hz = 0.9 * tr.freq_hz + 0.1 * freq
        tr.bw_hz = 0.9 * tr.bw_hz + 0.1 * bw
        if cfg.local_operator not in ok:
            ok.add(cfg.local_operator)  # keep showing the local operator something
            bearings[cfg.local_operator] = (bearings[cfg.local_operator][0],
                                            tr.last_az.get(cfg.local_operator, bearings[cfg.local_operator][1]))
            skip_local = True
        else:
            skip_local = False
        prof = guess_profile(freq, bw)  # stand-in for the real classifier
        eirp_max = prof.eirp_max_dbm.get(cfg.reg_domain, max(prof.eirp_max_dbm.values()))
        eirp = eirp_max - prof.eirp_spread_db / 2

        priors, fixes = [], {}
        bias = np.radians(cfg.bearing_bias_deg)
        n_ops = len(ok)
        for op, (h, m, p, hd) in meas.items():
            if op not in ok:
                continue  # rejected as an outlier this time
            az = bearings[op][1]
            s_rand = np.radians(m["sigma_random_deg"])
            if not (op == cfg.local_operator and skip_local):
                tr.add(op, p, az, s_rand, m["p_iso_dbm"], h["t_capture"])
                if op == cfg.local_operator:
                    tr.hist = (tr.hist + [(h["t_capture"], m["p_iso_dbm"], az)])[-120:]
            p_iso = float(np.mean(tr.p_iso.get(op, [m["p_iso_dbm"]])))
            x_r, cov_r, r_r = self._range_fix(p, az, p_iso, freq, prof, eirp, np.hypot(s_rand, bias))
            # Every operator's range guess shares the same unknowns (the drone's real
            # power, the terrain near it), so they are not independent: count them once.
            priors.append((x_r, cov_r * n_ops))
            fixes[op] = (az, x_r, cov_r, r_r)

        # A moving drone makes old bearings point at where it used to be: keep only the last 10 s.
        moving = trend(tr.hist)[2]
        now_t = meas[cfg.local_operator][0]["t_capture"]
        x, cov = tr.fuse(priors, bias, since=now_t - 10 if moving else None)
        lh, lm, lp, lhd = meas[cfg.local_operator]
        laz, lx_r, lcov_r, lr_r = fixes[cfg.local_operator]
        # Crossing lines can't overrule signal strength by more than ~3x its own
        # spread: that means the bearings are being fooled, so fall back.
        r_fused = float(np.linalg.norm(x - lp))
        if not lr_r / 4 <= r_fused <= lr_r * 4 or \
                any(np.dot(x - bearings[op][0], unit(bearings[op][1])) <= 0 for op in ok):
            x, cov = lx_r, lcov_r  # bearing lines run both ways; a fix behind someone is wrong
        tr.x = x
        rel, rel1 = x - lp, lx_r - lp
        a, b, ang = ellipse(cov)

        t = lh["sim_truth"]
        t_rel = np.array([t["emitter_east_m"], t["emitter_north_m"]]) - lp
        t_az = float(np.degrees(np.arctan2(t_rel[0], t_rel[1])) % 360)
        err, err1 = float(np.linalg.norm(rel - t_rel)), float(np.linalg.norm(rel1 - t_rel))

        rel_deg = wrap180(laz - lhd)
        side = "right" if rel_deg >= 0 else "left"
        where = ("straight ahead" if abs(rel_deg) < 10 else f"{abs(rel_deg):.0f}° to your {side}"
                 if abs(rel_deg) <= 100 else f"behind you, to the {side}")
        pa, (i1, i2) = lm["per_antenna"], lm["loudest"]
        reasons = [
            f"Loudest on your {pa[i1]['face']} antenna ({pa[i1]['dbm']:.0f} dBm), "
            f"{pa[i1]['dbm'] - pa[i2]['dbm']:.0f} dB louder than your {pa[i2]['face']} one, "
            f"which puts it {where}.",
            f"At that strength, a {prof.name[0].lower() + prof.name[1:]} (up to {eirp_max:.0f} dBm) would be "
            f"roughly {lr_r:.0f} m away.",
        ]
        mates = []
        for op, (h, m, p, hd) in meas.items():
            if op == cfg.local_operator or op not in ok:
                continue
            off = p - lp
            mates.append({"operator": op, "east_m": float(off[0]), "north_m": float(off[1]),
                          "bearing_deg": bearings[op][1]})
            dist = np.linalg.norm(off)
            side_m = "right" if wrap180(np.degrees(np.arctan2(off[0], off[1])) - lhd) >= 0 else "left"
            reasons.append(f"Crossed with teammate {op}'s bearing ({bearings[op][1]:.0f}°) "
                           f"from {dist:.0f} m to your {side_m}.")
        base = tr.baseline_m(cfg.local_operator)
        if base >= 5:
            reasons.append(f"Refined with {len(tr.obs)} bearings taken while walking {base:.0f} m.")

        guide = make_guidance(tr, lp, lhd, laz, float(np.linalg.norm(rel)), a)

        result = {
            "seq": lh["seq"],
            "guidance": guide,
            "operator": {"east_m": 0.0, "north_m": 0.0, "heading_deg": lhd,
                         "note": "Origin is this operator's current position."},
            "teammates": mates,
            "measurement": {k: lm[k] for k in ("freq_hz", "bandwidth_hz", "p_iso_dbm", "per_antenna")},
            "bearing_deg": laz, "bearing_sigma_deg": float(np.hypot(lm["sigma_random_deg"], cfg.bearing_bias_deg)),
            "assumed_emitter": {"type": prof.name, "eirp_dbm": eirp, "reg_domain": cfg.reg_domain},
            "fix": {"east_m": float(rel[0]), "north_m": float(rel[1]), "range_m": float(np.linalg.norm(rel)),
                    "ellipse_major_m": a, "ellipse_minor_m": b,
                    "ellipse_angle_deg_ccw_from_east": float(np.degrees(ang)),
                    "operators_used": len(meas), "bearings_used": len(tr.obs), "walk_baseline_m": base},
            "fix_your_signal_strength_only": {"east_m": float(rel1[0]), "north_m": float(rel1[1]), "range_m": lr_r},
            "sim_truth": {"east_m": float(t_rel[0]), "north_m": float(t_rel[1]),
                          "range_m": float(np.linalg.norm(t_rel)), "bearing_deg": t_az,
                          "profile": t["profile"], "motion": t.get("motion"), "eirp_dbm": t["eirp_dbm"], "alt_m": t["alt_m"],
                          "bearing_error_deg": wrap180(laz - t_az), "fix_error_m": err,
                          "signal_strength_only_error_m": err1},
            "ui_detection": {
                "id": f"t{tr.id}", "kind": "unknown", "status": "unknown", "title": "Unknown signal",
                "sub": f"{prof.name} at {freq/1e6:,.1f} MHz", "bandLabel": f"{freq/1e9:.3f} GHz",
                "conf": None, "x": float(rel[0]), "y": float(-rel[1]),  # the console's +y is south
                "a": a, "b": b, "rot": float(-ang), "vx": 0, "vy": 0, "reasons": reasons,
                # What the operator should do, in order. kind: alert, report, move, info.
                "distanceBand": guide["distance_band"], "distanceText": guide["distance_text"],
                "trend": guide["trend"], "actions": guide["actions"], "walk": guide["walk"],
            },
        }
        with self.lock:
            self.latest = result
        if not self.quiet:
            print(f"seq {lh['seq']} | {freq/1e9:.4f} GHz {bw/1e6:4.1f} MHz | you hear "
                  f"{lm['p_iso_dbm'] + cfg.ant_gain_dbi:6.1f} dBm, bearing {laz:5.1f}° (truth {t_az:5.1f}°) | "
                  f"fix E{rel[0]:+6.0f} N{rel[1]:+6.0f} m ±{a:.0f}/{b:.0f} from {len(meas)} operator(s) | "
                  f"error {err:4.0f} m (your signal strength alone {err1:4.0f} m)", flush=True)
            print(f"    -> {guide['distance_text']} ({guide['distance_band']}), trend {guide['trend']}: "
                  + " | ".join(x["text"] for x in guide["actions"]), flush=True)


def serve_http(loc: Localizer, port: int):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            with loc.lock:
                latest = loc.latest
            if self.path.startswith("/detections"):
                body = {"operator": latest["operator"] if latest else None,
                        "teammates": latest["teammates"] if latest else [],
                        "detections": [latest["ui_detection"]] if latest else []}
            elif self.path.startswith("/debug"):
                body = latest or {}
            elif self.path.startswith("/health"):
                body = {"ok": True}
            else:
                self.send_response(404)
                self.end_headers()
                return
            out = json.dumps(body, indent=2).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()


def main():
    cfg = load()
    loc = Localizer(cfg)
    threading.Thread(target=serve_http, args=(loc, cfg.http_port), daemon=True).start()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
    sock.bind(("0.0.0.0", cfg.localizer_port))
    print(f"localizer: expecting {cfg.num_operators} backpack(s) on udp/{cfg.localizer_port}; "
          f"results at http://localhost:{cfg.http_port}/detections", flush=True)
    while True:
        data, _ = sock.recvfrom(65535)
        try:
            loc.on_packet(data)
        except Exception as e:
            print(f"bad packet: {e}", flush=True)


if __name__ == "__main__":
    main()
