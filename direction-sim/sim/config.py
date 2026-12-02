"""Settings shared by the backpacks and the localizer.

Everything comes from environment variables, so docker-compose.yml (or your
shell) is the one place to change the scenario. Every backpack MUST get the
same scenario values: each one rebuilds the same simulated world from the same
seed and differs only in which operator it is.

Where a default comes from a datasheet or measurement study, the comment says
so. Values marked ASSUMED are placeholders: replace them with numbers you
measure on your own HackRF and antennas.
"""
import os
from dataclasses import dataclass

C = 299_792_458.0  # speed of light, m/s


def _f(name, default):
    v = os.environ.get(name)
    return float(v) if v not in (None, "") else float(default)


def _s(name, default):
    return os.environ.get(name) or default


@dataclass(frozen=True)
class Config:
    # --- team ---------------------------------------------------------------
    num_operators: int        # backpacks sharing bearings
    operator_spacing_m: float # how far apart the operators walk (side by side)
    local_operator: int       # whose screen this is: results are relative to them
    # --- antennas (per backpack) -------------------------------------------
    num_antennas: int
    array_radius_m: float
    ant_gain_dbi: float
    ant_hpbw_deg: float
    ant_fbr_db: float
    pattern_error_db: float
    # --- radio (HackRF One) -------------------------------------------------
    fs_hz: float
    n_samples: int
    noise_figure_db: float
    true_cal_db: float
    agc_target_dbfs: float
    # --- scenario -------------------------------------------------------------
    seed: int
    profile: str
    motion: str               # hover, approach, cross, or random
    reg_domain: str
    frame_interval_s: float
    epoch_s: float
    sim_t0: float
    range_min_m: float
    range_max_m: float
    alt_min_m: float
    alt_max_m: float
    heading_deg: float
    speed_mps: float
    path_loss_exp: float
    shadowing_db: float
    fading_k_db: float
    iq_file: str
    iq_file_format: str
    iq_file_rate_hz: float
    iq_file_center_hz: float
    # --- localizer --------------------------------------------------------------
    cal_db: float
    assumed_path_loss_exp: float
    assumed_altitude_m: float
    bearing_bias_deg: float
    detect_threshold_db: float
    # --- networking --------------------------------------------------------------
    localizer_host: str
    localizer_port: int
    http_port: int


def load() -> Config:
    return Config(
        num_operators=int(_f("NUM_OPERATORS", 2)),
        operator_spacing_m=_f("OPERATOR_SPACING_M", 300),
        local_operator=int(_f("LOCAL_OPERATOR", 1)),
        num_antennas=int(_f("NUM_ANTENNAS", 4)),
        array_radius_m=_f("ARRAY_RADIUS_M", 0.15),          # antennas on the faces of a backpack frame
        # Directional patch: ~8 dBi, ~70° beam, ~20 dB front-to-back. ASSUMED typical
        # values; use your antenna's datasheet.
        ant_gain_dbi=_f("ANT_GAIN_DBI", 8),
        ant_hpbw_deg=_f("ANT_HPBW_DEG", 70),
        ant_fbr_db=_f("ANT_FBR_DB", 20),
        pattern_error_db=_f("PATTERN_ERROR_DB", 1.0),        # ASSUMED
        # HackRF One: 2-20 MS/s, 8-bit I/Q (Great Scott Gadgets docs).
        fs_hz=_f("SAMPLE_RATE_HZ", 20e6),
        n_samples=int(_f("FRAME_SAMPLES", 4096)),
        noise_figure_db=_f("NOISE_FIGURE_DB", 11),           # ASSUMED; measure yours
        true_cal_db=_f("TRUE_CAL_DB", 22),                   # ASSUMED hardware truth (hidden from localizer)
        agc_target_dbfs=_f("AGC_TARGET_DBFS", -18),
        seed=int(_f("SEED", 7)),
        profile=_s("EMITTER_PROFILE", "random"),
        motion=_s("DRONE_MOTION", "random"),
        reg_domain=_s("REG_DOMAIN", "FCC").upper(),
        frame_interval_s=_f("FRAME_INTERVAL_S", 0.5),
        epoch_s=_f("EMITTER_EPOCH_S", 120),
        sim_t0=_f("SIM_T0", 1_767_225_600),
        range_min_m=_f("RANGE_MIN_M", 200),
        range_max_m=_f("RANGE_MAX_M", 2000),
        alt_min_m=_f("ALT_MIN_M", 30),
        alt_max_m=_f("ALT_MAX_M", 120),
        heading_deg=_f("OPERATOR_HEADING_DEG", 30),
        speed_mps=_f("OPERATOR_SPEED_MPS", 1.4),
        # A drone in the air is close to free space (n ~ 2); see README.
        path_loss_exp=_f("PATH_LOSS_EXP", 2.1),
        shadowing_db=_f("SHADOWING_DB", 3.0),                # ASSUMED
        fading_k_db=_f("FADING_K_DB", 10),                   # ASSUMED (strong line of sight)
        iq_file=_s("EMITTER_IQ_FILE", ""),
        iq_file_format=_s("EMITTER_IQ_FORMAT", "cs8"),
        iq_file_rate_hz=_f("EMITTER_IQ_RATE_HZ", 20e6),
        iq_file_center_hz=_f("EMITTER_IQ_CENTER_HZ", 0),
        cal_db=_f("CAL_DB", 22),
        assumed_path_loss_exp=_f("ASSUMED_PATH_LOSS_EXP", 2.1),
        assumed_altitude_m=_f("ASSUMED_ALTITUDE_M", 60),
        bearing_bias_deg=_f("BEARING_BIAS_DEG", 3.0),
        detect_threshold_db=_f("DETECT_THRESHOLD_DB", 2),
        localizer_host=_s("LOCALIZER_HOST", "localizer"),
        localizer_port=int(_f("LOCALIZER_PORT", 5600)),
        http_port=int(_f("HTTP_PORT", 8080)),
    )
