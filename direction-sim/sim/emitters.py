"""Emitter catalog: what the simulated drones transmit.

Powers come from manufacturer specs and FCC filings (see README). They are
maximum EIRP. Real radios turn power down when the link is good, so the sim
draws each drone's actual power between (max - 6 dB) and max.

The localizer uses the SAME catalog the other way round: once the classifier
says "this looks like a DJI video link", the catalog says how loud that kind of
transmitter is. That is what lets signal strength be turned into distance.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    key: str
    name: str
    band_lo_hz: float
    band_hi_hz: float
    bandwidth_hz: float
    eirp_max_dbm: dict        # per regulatory domain
    eirp_spread_db: float     # how much below max the real power may be
    waveform: str             # "ofdm" or "chirp"


CATALOG = {
    # DJI O3 / O3 Pro video link. EIRP from DJI spec pages: 2.4 GHz <=28.5 dBm FCC,
    # <=20 dBm CE. Real channels are up to 40 MHz wide; 10 MHz fits inside one
    # 20 MS/s HackRF capture.
    "dji_video_24": Profile("dji_video_24", "DJI-style video link (2.4 GHz)", 2.400e9, 2.4835e9, 10e6,
                            {"FCC": 28.5, "CE": 20.0}, 6, "ofdm"),
    # Same family at 5.8 GHz: <=31.5 dBm FCC, <=14 dBm CE.
    "dji_video_58": Profile("dji_video_58", "DJI-style video link (5.8 GHz)", 5.725e9, 5.850e9, 10e6,
                            {"FCC": 31.5, "CE": 14.0}, 6, "ofdm"),
    # ExpressLRS 900 MHz control link (LoRa). Modules run 100 mW to 1 W (20-30 dBm).
    # 500 kHz LoRa bandwidth is ASSUMED (typical); EU builds should use 868 MHz at low power.
    "elrs_900": Profile("elrs_900", "Long-range control link (900 MHz)", 902e6, 928e6, 500e3,
                        {"FCC": 30.0, "CE": 14.0}, 10, "chirp"),
    # Analog FPV video transmitter, 5.8 GHz, 25-800 mW typical (14-29 dBm), some
    # up to 1.6 W. ~8 MHz occupied bandwidth is ASSUMED.
    "fpv_analog_58": Profile("fpv_analog_58", "Analog FPV video (5.8 GHz)", 5.645e9, 5.945e9, 8e6,
                             {"FCC": 29.0, "CE": 29.0}, 15, "ofdm"),
}


def band_of(freq_hz: float) -> str:
    if freq_hz < 1.5e9:
        return "900"
    if freq_hz < 3e9:
        return "2.4"
    return "5.8"


def guess_profile(freq_hz: float, bandwidth_hz: float) -> Profile:
    """A stand-in for the real classifier: pick the catalog entry whose band and
    width best match what was measured. Replace with the classifier's label."""
    band = band_of(freq_hz)
    cands = [p for p in CATALOG.values() if band_of(p.band_lo_hz) == band]
    return min(cands, key=lambda p: abs(p.bandwidth_hz - bandwidth_hz) / p.bandwidth_hz)
