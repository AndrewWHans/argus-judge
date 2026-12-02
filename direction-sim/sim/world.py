"""The simulated world: operators, their backpack antennas, and the emitter.

Coordinates are metres east/north (plus height). Bearings are compass degrees,
clockwise from north. Every backpack calls these with the same Config and time,
so they all agree on the world without talking to each other.
"""
from dataclasses import dataclass

import numpy as np

from .config import C, Config
from .emitters import CATALOG

ANTENNA_HEIGHT_M = 1.5  # backpack height


def unit(az_deg):
    a = np.radians(az_deg)
    return np.array([np.sin(a), np.cos(a)])


def wrap180(deg):
    return (deg + 180.0) % 360.0 - 180.0


def boresight_deg(cfg: Config, ant_id: int, heading: float) -> float:
    """Antenna 1 faces forward; the rest go clockwise (4: front, right, back, left)."""
    return (heading + (ant_id - 1) * 360.0 / cfg.num_antennas) % 360


def pattern_db(cfg: Config, off_axis_deg, elev_deg=0.0):
    """Directional antenna gain in dBi. 3GPP-style sector model: loss grows as
    12*(angle/beamwidth)^2, capped at the front-to-back ratio."""
    off = np.abs(wrap180(np.asarray(off_axis_deg, dtype=float)))
    az_loss = np.minimum(12 * (off / cfg.ant_hpbw_deg) ** 2, cfg.ant_fbr_db)
    el_loss = min(12 * (elev_deg / 70.0) ** 2, 20.0)  # same vertical beam on every antenna
    return cfg.ant_gain_dbi - az_loss - el_loss


def operator_pose(cfg: Config, op_id: int, t: float):
    """Operators walk side by side, OPERATOR_SPACING_M apart, same heading.
    In the real system this is each backpack's GPS + compass."""
    side = np.array([np.cos(np.radians(cfg.heading_deg)), -np.sin(np.radians(cfg.heading_deg))])
    pos = unit(cfg.heading_deg) * cfg.speed_mps * (t - cfg.sim_t0) + side * (op_id - 1) * cfg.operator_spacing_m
    return pos, cfg.heading_deg


@dataclass(frozen=True)
class Emitter:
    epoch: int
    profile_key: str
    pos: np.ndarray        # east, north (m)
    alt_m: float
    freq_hz: float         # centre of its signal
    tuned_hz: float        # where the sweep parked the radios
    eirp_dbm: float
    shadow_db: float
    pattern_err_db: np.ndarray  # [operator, antenna]: how far each antenna strays from its datasheet
    motion: str = "hover"       # hover, approach, or cross


def emitter_at(cfg: Config, t: float) -> Emitter:
    """A new random emitter every epoch_s seconds, in front of operator 1. The
    radios are assumed to have already swept the band and parked on it."""
    k = int(t // cfg.epoch_s)
    rng = np.random.default_rng([cfg.seed, k])
    key = cfg.profile if cfg.profile in CATALOG else str(rng.choice(sorted(CATALOG)))
    p = CATALOG[key]
    p0, heading = operator_pose(cfg, 1, k * cfg.epoch_s)
    bearing = heading + rng.uniform(-70, 70)
    rng_m = rng.uniform(cfg.range_min_m, cfg.range_max_m)
    f = rng.uniform(p.band_lo_hz + p.bandwidth_hz / 2, p.band_hi_hz - p.bandwidth_hz / 2)
    room = cfg.fs_hz * 0.4 - p.bandwidth_hz / 2  # keep it inside the 20 MHz capture
    bin_hz = cfg.fs_hz / cfg.n_samples
    tuned = f - round(rng.uniform(-room, room) / bin_hz) * bin_hz
    eirp_max = p.eirp_max_dbm.get(cfg.reg_domain, max(p.eirp_max_dbm.values()))
    # Half the drones hover, 30% fly toward the operator, 20% fly across.
    motion = cfg.motion if cfg.motion in ("hover", "approach", "cross") else \
        str(rng.choice(["hover", "approach", "cross"], p=[0.5, 0.3, 0.2]))
    speed = rng.uniform(5, 12)
    dt = t - k * cfg.epoch_s
    start = p0 + unit(bearing) * rng_m
    if motion == "approach":  # straight at where the operator was, stopping 120 m short
        pos = start - unit(bearing) * min(speed * dt, max(rng_m - 120, 0))
    elif motion == "cross":
        pos = start + unit(bearing + 90 * rng.choice([-1, 1])) * speed * dt
    else:
        pos = start
    return Emitter(
        epoch=k, profile_key=key, motion=motion,
        pos=pos,
        alt_m=rng.uniform(cfg.alt_min_m, cfg.alt_max_m),
        freq_hz=f, tuned_hz=tuned,
        eirp_dbm=eirp_max - rng.uniform(0, p.eirp_spread_db),
        shadow_db=rng.normal(0, cfg.shadowing_db),
        pattern_err_db=rng.normal(0, cfg.pattern_error_db, (16, cfg.num_antennas)),
    )


def path_loss_db(r_m, freq_hz, n):
    """Log-distance path loss: free space to 1 m, then exponent n."""
    return 20 * np.log10(4 * np.pi * freq_hz / C) + 10 * n * np.log10(np.maximum(r_m, 1.0))


def range_from_path_loss(pl_db, freq_hz, n):
    return 10 ** ((pl_db - 20 * np.log10(4 * np.pi * freq_hz / C)) / (10 * n))
