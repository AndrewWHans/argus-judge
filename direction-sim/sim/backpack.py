"""One operator's backpack: four directional antennas (front, right, back,
left) on an RF switch feeding one HackRF.

Run one copy per operator: OPERATOR_ID=1, 2, ...

Every FRAME_INTERVAL_S the backpack steps the switch through all four antennas
and captures a short burst on each. What each antenna hears depends on:
  * which way it faces versus where the emitter is (its beam pattern),
  * distance (path loss), terrain (shadowing), multipath (fading),
  * receiver noise (kTB + noise figure).
Then the HackRF part: gain stages (LNA 0-40 dB in 8 dB steps, VGA 0-62 dB in
2 dB steps), automatic gain control, and 8-bit I/Q samples that clip when the
signal is too strong.

No timing or phase is used anywhere. Direction comes only from which antenna
hears the signal loudest, and by how much.
"""
import json
import os
import socket
import struct
import time

import numpy as np

from .config import Config, load
from .emitters import CATALOG
from .world import (ANTENNA_HEIGHT_M, boresight_deg, emitter_at,
                    operator_pose, path_loss_db, pattern_db, unit)

_file_cache = {}


def _load_iq_file(cfg: Config):
    if cfg.iq_file not in _file_cache:
        fmt = cfg.iq_file_format.lower()
        if fmt == "npy":
            data = np.load(cfg.iq_file, mmap_mode="r")
        elif fmt == "cs8":   # hackrf_transfer -r output: interleaved int8 I/Q
            data = np.memmap(cfg.iq_file, dtype=np.int8, mode="r")
        elif fmt == "cf32":  # GNU Radio file sink default: interleaved float32 I/Q
            data = np.memmap(cfg.iq_file, dtype=np.float32, mode="r")
        else:
            raise SystemExit(f"EMITTER_IQ_FORMAT must be cs8, cf32 or npy, not {fmt}")
        _file_cache[cfg.iq_file] = data
    return _file_cache[cfg.iq_file]


def _file_chunk(cfg: Config, index: int, n: int):
    """A capture-sized slice of a real recording, resampled to our sample rate."""
    data = _load_iq_file(cfg)
    complex_input = np.iscomplexobj(data)
    total = data.size if complex_input else data.size // 2
    l_in = max(16, int(round(n * cfg.iq_file_rate_hz / cfg.fs_hz)))
    start = (index * 7919 * l_in) % max(1, total - l_in)
    if complex_input:
        x = np.asarray(data[start:start + l_in], dtype=complex)
    else:
        raw = np.asarray(data[2 * start:2 * (start + l_in)], dtype=float)
        x = raw[0::2] + 1j * raw[1::2]
    x = x - x.mean()  # HackRF recordings carry a DC spike
    Xi = np.fft.fft(x)
    X = np.zeros(n, dtype=complex)
    h = min(n, l_in) // 2
    X[:h], X[-h:] = Xi[:h], Xi[-h:]
    return np.fft.ifft(X)


def baseband(cfg: Config, em, rng, index: int):
    """Unit-power baseband signal of the emitter, as the radio sees it."""
    n, fs = cfg.n_samples, cfg.fs_hz
    p = CATALOG[em.profile_key]
    offset = em.freq_hz - em.tuned_hz
    t = np.arange(n) / fs
    if cfg.iq_file:
        x = _file_chunk(cfg, index, n)
        centre = cfg.iq_file_center_hz or em.freq_hz
        x = x * np.exp(2j * np.pi * (centre - em.tuned_hz) * t)
    elif p.waveform == "chirp":  # LoRa-like up-chirp across the bandwidth
        t_sym = 2 ** 7 / p.bandwidth_hz
        t0 = rng.uniform(0, t_sym)
        f_inst = offset - p.bandwidth_hz / 2 + ((t + t0) % t_sym) / t_sym * p.bandwidth_hz
        x = np.exp(2j * np.pi * np.cumsum(f_inst) / fs)
    else:  # OFDM-like: random QPSK on every subcarrier inside the bandwidth
        bin_hz = fs / n
        half = int(p.bandwidth_hz / 2 / bin_hz)
        centre = int(round(offset / bin_hz))
        X = np.zeros(n, dtype=complex)
        bins = np.arange(centre - half, centre + half + 1)
        X[bins % n] = np.exp(1j * np.pi / 2 * rng.integers(0, 4, bins.size) + 1j * np.pi / 4)
        x = np.fft.ifft(X)
    return x / np.sqrt(np.mean(np.abs(x) ** 2))


def rician(rng, k_db):
    k = 10 ** (k_db / 10)
    scatter = (rng.standard_normal() + 1j * rng.standard_normal()) / np.sqrt(2)
    return np.sqrt(k / (k + 1)) + np.sqrt(1 / (k + 1)) * scatter


def split_gain(total_db: int):
    """Total gain -> HackRF LNA (0-40, 8 dB steps) + VGA (0-62, 2 dB steps)."""
    lna = int(min(40, max(0, (total_db - 16) // 8 * 8)))
    vga = int(min(62, max(0, total_db - lna)))
    return lna, vga


class Backpack:
    def __init__(self, cfg: Config, op_id: int):
        self.cfg = cfg
        self.op_id = op_id
        self.gain_db = [32] * cfg.num_antennas  # Great Scott Gadgets' suggested start: LNA 16 + VGA 16

    def capture(self, seq: int):
        """Step the switch through every antenna. Returns (packet, header)."""
        cfg = self.cfg
        t = seq * cfg.frame_interval_s
        em = emitter_at(cfg, t)
        op_pos, heading = operator_pose(cfg, self.op_id, t)
        d = em.pos - op_pos
        horiz = float(np.linalg.norm(d))
        slant = float(np.hypot(horiz, em.alt_m - ANTENNA_HEIGHT_M))
        elev = float(np.degrees(np.arctan2(em.alt_m - ANTENNA_HEIGHT_M, horiz)))
        az_true = float(np.degrees(np.arctan2(d[0], d[1])) % 360)
        base_dbm = em.eirp_dbm - path_loss_db(slant, em.freq_hz, cfg.path_loss_exp) + em.shadow_db
        noise_dbm = -174 + 10 * np.log10(cfg.fs_hz) + cfg.noise_figure_db  # kTB + noise figure
        common = rician(np.random.default_rng([cfg.seed, em.epoch, seq, self.op_id, 0]), cfg.fading_k_db)

        ports, chunks = [], []
        for a in range(1, cfg.num_antennas + 1):
            rng = np.random.default_rng([cfg.seed, em.epoch, seq, self.op_id, a])
            bore = boresight_deg(cfg, a, heading)
            gain_dbi = float(pattern_db(cfg, az_true - bore, elev)) + em.pattern_err_db[self.op_id - 1, a - 1]
            rx_dbm = base_dbm + gain_dbi
            y = baseband(cfg, em, rng, seq * 16 + a) * np.sqrt(10 ** (rx_dbm / 10))  # sqrt(mW)
            y *= common * rician(rng, 20)  # shared multipath + a little per antenna
            y += np.sqrt(10 ** (noise_dbm / 10) / 2) * (rng.standard_normal(y.size) + 1j * rng.standard_normal(y.size))

            # HackRF: dBFS = dBm + gain + calibration; 8-bit I/Q, clipping at full scale.
            lna, vga = split_gain(self.gain_db[a - 1])
            scale = 10 ** ((lna + vga + cfg.true_cal_db) / 20) * 127
            iq = np.empty(2 * y.size, dtype=np.int8)
            iq[0::2] = np.clip(np.round(y.real * scale), -127, 127)
            iq[1::2] = np.clip(np.round(y.imag * scale), -127, 127)
            clipped = float(np.mean(np.abs(iq) >= 127))

            # AGC for this antenna's next capture: back off fast if clipping.
            p_dbfs = 10 * np.log10(np.mean((iq.astype(float) / 127) ** 2) + 1e-12)
            step = -12 if clipped > 0.001 else np.clip(cfg.agc_target_dbfs - p_dbfs, -12, 12)
            self.gain_db[a - 1] = int(np.clip(2 * round((self.gain_db[a - 1] + step) / 2), 0, 102))

            ports.append({"ant_id": a, "boresight_deg": bore, "lna_db": lna, "vga_db": vga,
                          "clipped_fraction": clipped, "sim_rx_dbm": rx_dbm})
            chunks.append(iq.tobytes())

        header = {
            "op_id": self.op_id, "num_operators": cfg.num_operators, "seq": seq, "t_capture": t,
            "tuned_hz": em.tuned_hz, "fs_hz": cfg.fs_hz, "n": cfg.n_samples, "ports": ports,
            # Backpack GPS + compass.
            "nav": {"east_m": float(op_pos[0]), "north_m": float(op_pos[1]), "heading_deg": heading},
            # Ground truth, for scoring the simulation only. A real radio never knows this.
            "sim_truth": {"epoch": em.epoch, "profile": em.profile_key, "motion": em.motion,
                          "emitter_east_m": float(em.pos[0]), "emitter_north_m": float(em.pos[1]),
                          "alt_m": em.alt_m, "freq_hz": em.freq_hz, "eirp_dbm": em.eirp_dbm},
        }
        hj = json.dumps(header).encode()
        return struct.pack("!I", len(hj)) + hj + b"".join(chunks), header


def main():
    cfg = load()
    op_id = int(os.environ.get("OPERATOR_ID", "1"))
    bp = Backpack(cfg, op_id)
    print(f"backpack {op_id}: {cfg.num_antennas} directional antennas on one HackRF "
          f"({cfg.fs_hz/1e6:.0f} MS/s), sending to {cfg.localizer_host}:{cfg.localizer_port}", flush=True)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    warned = False
    while True:
        seq = int(time.time() // cfg.frame_interval_s) + 1
        time.sleep(max(0.0, seq * cfg.frame_interval_s - time.time()))
        packet, h = bp.capture(seq)
        try:
            sock.sendto(packet, (cfg.localizer_host, cfg.localizer_port))
            warned = False
        except OSError as e:
            if not warned:
                print(f"backpack {op_id}: localizer not reachable yet ({e}); retrying", flush=True)
                warned = True
        if seq % 10 == 0:
            levels = ", ".join(f"{p['sim_rx_dbm']:.0f}" for p in h["ports"])
            gains = ", ".join(str(p["lna_db"] + p["vga_db"]) for p in h["ports"])
            print(f"backpack {op_id} seq {seq}: front/right/back/left hear {levels} dBm, "
                  f"gains {gains} dB", flush=True)


if __name__ == "__main__":
    main()
