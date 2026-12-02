"""Emulators for the RF gear U.S. field operators actually carry. Each one
publishes what its ATAK integration would: Cursor-on-Target (CoT) events.

Device classes (from public product information):
  wearable  - plate-carrier early-warning detector (MyDefence Wingman /
              DroneShield RfPatrol class). Passive. Says a drone link is present,
              on which band, and how strong. No direction.
  backpack  - dismounted EW / counter-drone backpack (CACI BEAM 3.0 / TLS Manpack
              class). Detects 30 MHz-6 GHz, direction-finds, and for drone
              protocols in its library can locate the drone and its operator.
  handheld  - hand-carried direction finder (DroneShield RfRecon / Heaviside MOTH
              class). The soldier points a directional antenna; it gives a bearing
              while it is pointed at the signal.

Real products' exact CoT messages and accuracy figures are not public. These
emulators use the standard CoT format and the ASSUMED performance values below.
To use a real product, write a small adapter that maps its messages onto the
same events (drone point, line of bearing, presence alert).
"""
import dataclasses
import os

import numpy as np

from . import cot
from .config import Config
from .emitters import CATALOG
from .world import emitter_at, operator_pose, path_loss_db, unit, wrap180

# ASSUMED performance per device class. Replace with figures from the unit's own gear.
DEVICE = {
    "wearable": {"sensitivity_dbm": -85, "label": "wearable drone detector"},
    "backpack": {"sensitivity_dbm": -100, "bearing_sigma_deg": 3.0, "decoded_ce_m": 15.0,
                 "label": "EW backpack"},
    "handheld": {"sensitivity_dbm": -92, "bearing_sigma_deg": 8.0, "pointed_fraction": 0.6,
                 "label": "handheld direction finder"},
}
# Drone links an EW backpack's threat library can fully decode (position of drone and pilot).
DECODABLE = {"dji_video_24", "dji_video_58"}
BAND_NAME = {"dji_video_24": "2.4 GHz", "dji_video_58": "5.8 GHz", "elrs_900": "900 MHz",
             "fpv_analog_58": "5.8 GHz"}
PROTOCOL = {"dji_video_24": "DJI-type control/video link", "dji_video_58": "DJI-type control/video link",
            "elrs_900": "long-range FPV control link", "fpv_analog_58": "analog FPV video"}


def squad_from_env():
    """Who carries what. Default: an EW specialist with the backpack, two
    riflemen with wearables (one is the untrained operator using Argus), and a
    soldier with a handheld direction finder."""
    kits = os.environ.get("SQUAD", "backpack,wearable,wearable,handheld").split(",")
    return [k.strip() for k in kits if k.strip()]


@dataclasses.dataclass
class Member:
    idx: int          # 1-based, also their position in the squad line
    kit: str
    callsign: str


class Squad:
    """Simulates every squad member's sensor each capture and returns CoT."""

    def __init__(self, cfg: Config, kits, spacing_m=None):
        spacing = float(os.environ.get("SQUAD_SPACING_M", 80)) if spacing_m is None else spacing_m
        self.cfg = dataclasses.replace(cfg, operator_spacing_m=spacing, num_operators=len(kits))
        names = {"backpack": "EW", "wearable": "RIFLE", "handheld": "DF"}
        self.members = [Member(i + 1, k, f"{names[k]}-{i + 1}") for i, k in enumerate(kits)]
        self.anchor = None  # map positions start where the squad stands when the demo begins

    def pilot_pos(self, em):
        """Where the drone's operator stands: further out, behind the drone."""
        rng = np.random.default_rng([self.cfg.seed, em.epoch, 77])
        p0, _ = operator_pose(self.cfg, 1, em.epoch * self.cfg.epoch_s)
        d = em.pos - p0
        az = np.degrees(np.arctan2(d[0], d[1])) + rng.uniform(-25, 25)
        return em.pos + unit(az) * rng.uniform(300, 1200)

    def step(self, t):
        cfg = self.cfg
        if self.anchor is None:
            self.anchor = operator_pose(cfg, 1, t)[0].copy()
        A = self.anchor  # subtract from every position that goes into CoT
        em = emitter_at(cfg, t)
        prof = CATALOG[em.profile_key]
        band, proto = BAND_NAME[em.profile_key], PROTOCOL[em.profile_key]
        events, truth = [], {}
        for m in self.members:
            p, heading = operator_pose(cfg, m.idx, t)
            pa = p - A
            events.append(cot.event(f"SQUAD-{m.idx}", cot.T_FRIEND, pa[0], pa[1], t, ce=5,
                                    callsign=m.callsign, extra={"kit": m.kit, "heading": f"{heading:.1f}"}))
            d = em.pos - p
            horiz = float(np.linalg.norm(d))
            slant = float(np.hypot(horiz, em.alt_m - 1.5))
            az = float(np.degrees(np.arctan2(d[0], d[1])) % 360)
            rng = np.random.default_rng([cfg.seed, em.epoch, int(t * 10), m.idx])
            rx = em.eirp_dbm - path_loss_db(slant, em.freq_hz, cfg.path_loss_exp) + em.shadow_db + rng.normal(0, 2)
            dev = DEVICE[m.kit]
            truth[m.idx] = {"range_m": horiz, "bearing_deg": az, "rx_dbm": rx}
            if rx < dev["sensitivity_dbm"]:
                continue
            rf = {"band": band, "protocol": proto, "rssi_dbm": f"{rx:.1f}", "source": m.kit,
                  "sensor": m.callsign, "freq_mhz": f"{em.freq_hz / 1e6:.1f}",
                  "bandwidth_mhz": f"{prof.bandwidth_hz / 1e6:.1f}"}
            if m.kit == "wearable":
                # Presence only: "a drone link is within range of me". The point is the
                # wearer's own position, with the detector's reach as the error radius.
                events.append(cot.event(f"WEAR-{m.idx}-ALERT", cot.T_UNKNOWN_UAV, pa[0], pa[1], t,
                                        ce=2000, callsign=f"Drone link ({band})", how="m-f",
                                        remarks=f"{proto} detected. Direction unknown.",
                                        rf=dict(rf, kind="presence")))
                continue
            if m.kit == "handheld" and rng.random() > dev["pointed_fraction"]:
                continue  # the antenna isn't pointed at it right now
            meas_az = (az + rng.normal(0, dev["bearing_sigma_deg"])) % 360
            end = pa + unit(meas_az) * 4000
            events.append(cot.event(f"{m.kit.upper()}-{m.idx}-LOB", cot.T_LINE, pa[0], pa[1], t,
                                    callsign=f"LOB {meas_az:.0f}° ({band})", links=[tuple(pa), tuple(end)],
                                    rf=dict(rf, kind="lob", bearing_deg=f"{meas_az:.1f}",
                                            sigma_deg=dev["bearing_sigma_deg"])))
            if m.kit == "backpack" and em.profile_key in DECODABLE:
                # The threat library decodes the link: drone and pilot positions.
                dp = em.pos - A + rng.normal(0, dev["decoded_ce_m"], 2)
                pp = self.pilot_pos(em) - A + rng.normal(0, 2 * dev["decoded_ce_m"], 2)
                events.append(cot.event(f"BACKPACK-{m.idx}-UAV", cot.T_HOSTILE_UAV, dp[0], dp[1], t,
                                        ce=dev["decoded_ce_m"], callsign=f"UAV ({band})",
                                        rf=dict(rf, kind="decoded")))
                events.append(cot.event(f"BACKPACK-{m.idx}-PILOT", cot.T_HOSTILE_GROUND, pp[0], pp[1], t,
                                        ce=2 * dev["decoded_ce_m"], callsign="UAV operator",
                                        rf=dict(rf, kind="pilot")))
        return events, {"em": em, "members": truth, "pilot": self.pilot_pos(em)}
