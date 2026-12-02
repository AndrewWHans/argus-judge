"""Live HackRF path (ui.hackrf, ui.live, ui.live_cli) with a fake radio: no hardware, no models."""

from __future__ import annotations

import json

import numpy as np
import pytest

from ui import hackrf, live, live_cli

FS = 20e6
SETTLE = int(hackrf.SETTLE_SECONDS * FS)


def ci8(iq: np.ndarray) -> bytes:
    return hackrf.to_ci8(iq)


def air(samples: int, tone_hz: float = 2e6, on: slice | None = None, dc: complex = 0.0, seed: int = 0) -> np.ndarray:
    """Noise, plus a tone at `tone_hz` from the tuned centre during `on`, plus a DC offset."""
    rng = np.random.default_rng(seed)
    iq = 0.02 * (rng.standard_normal(samples) + 1j * rng.standard_normal(samples))
    if on is not None:
        t = np.arange(samples)[on] / FS
        iq[on] += 0.4 * np.exp(2j * np.pi * tone_hz * t)
    return (iq + dc).astype(np.complex64)


class FakeRadio:
    """Stands in for hackrf_transfer / hackrf_info; remembers every command."""

    def __init__(self, iq: np.ndarray | None = None, code: int = 0, stderr: str = "", info: str = ""):
        self.iq, self.code, self.stderr, self.info = iq, code, stderr, info
        self.commands: list[list[str]] = []

    def __call__(self, command, timeout):
        self.commands.append(command)
        if command[0] == "hackrf_info":
            return self.code, self.info.encode(), self.stderr
        samples = int(command[command.index("-n") + 1])
        iq = self.iq if self.iq is not None else air(samples)
        return self.code, ci8(iq[:samples]), self.stderr


def test_capture_receives_only_and_passes_settings():
    radio = FakeRadio()
    hackrf.capture(2437e6, seconds=0.01, lna_db=16, vga_db=30, runner=radio)
    command = radio.commands[0]
    assert command[:3] == ["hackrf_transfer", "-r", "-"]
    assert "-t" not in command and "-c" not in command
    assert command[command.index("-f") + 1] == "2437000000"
    assert command[command.index("-s") + 1] == "20000000"
    assert command[command.index("-l") + 1] == "16" and command[command.index("-g") + 1] == "30"
    assert command[command.index("-a") + 1] == "0"  # amplifier off unless asked
    assert int(command[command.index("-n") + 1]) == SETTLE + int(0.01 * FS)


def test_capture_drops_settling_and_removes_dc():
    samples = SETTLE + int(0.01 * FS)
    iq = air(samples, dc=0.25 + 0.1j)
    iq[:SETTLE] = 0.9  # a settling transient the capture must drop
    rec = hackrf.capture(915e6, seconds=0.01, runner=FakeRadio(iq))
    assert len(rec.iq) == int(0.01 * FS)
    assert rec.sample_rate_hz == FS and rec.center_frequency_hz == 915e6 and rec.datatype == "ci8"
    assert abs(rec.iq.mean()) < 1e-3
    assert np.abs(rec.iq).max() < 0.5  # the 0.9 transient is gone


@pytest.mark.parametrize("kwargs, message", [
    ({"lna_db": 20}, "LNA"), ({"vga_db": 63}, "VGA"), ({"vga_db": 3}, "VGA"), ({"seconds": 5.0}, "0.001 to 2 s"),
])
def test_capture_refuses_bad_gains(kwargs, message):
    with pytest.raises(hackrf.HackRFError, match=message):
        hackrf.capture(2437e6, runner=FakeRadio(), **kwargs)


def test_capture_refuses_frequency_out_of_range():
    with pytest.raises(hackrf.HackRFError, match="1 MHz to 6 GHz"):
        hackrf.capture(7e9, runner=FakeRadio())


@pytest.mark.parametrize("stderr, message", [
    ("hackrf_open() failed: HACKRF_ERROR_NOT_FOUND (-5)", "No HackRF found"),
    ("hackrf_open() failed: Resource busy", "in use by another program"),
    ("hackrf_open() failed: LIBUSB_ERROR_ACCESS", "No permission"),
])
def test_failures_are_explained(stderr, message):
    with pytest.raises(hackrf.HackRFError, match=message):
        hackrf.capture(2437e6, runner=FakeRadio(code=1, stderr=stderr))


def test_missing_tool_says_how_to_install(monkeypatch):
    monkeypatch.setattr(hackrf.shutil, "which", lambda name: None)
    with pytest.raises(hackrf.HackRFError, match="sudo apt install hackrf"):
        hackrf.run(["hackrf_info"], 1.0)


def test_check_reads_the_board():
    info = "hackrf_info version: 2024.02.1\nFound HackRF\nIndex: 0\nSerial number: 0000000000000000a06063c8234e925f\n" \
           "Board ID Number: 2 (HackRF One)\nFirmware Version: 2024.02.1 (API:1.08)\n"
    board = hackrf.check(FakeRadio(info=info))
    assert board.serial.endswith("234e925f") and board.firmware.startswith("2024.02.1")
    with pytest.raises(hackrf.HackRFError, match="No HackRF found"):
        hackrf.check(FakeRadio(code=1, info="No HackRF boards found.\n"))


def test_sigmf_round_trip(tmp_path):
    rec = hackrf.capture(433.92e6, seconds=0.01, runner=FakeRadio())
    meta = hackrf.save_sigmf(rec, tmp_path, lna_db=24, vga_db=20, amp=False)
    info = json.loads(meta.read_text())
    assert info["global"]["core:datatype"] == "ci8" and info["global"]["argus:settings"]["lna_db"] == 24
    back = hackrf.load_sigmf(meta.with_name(meta.name.replace(".sigmf-meta", ".sigmf-data")))
    assert back.sample_rate_hz == FS and back.center_frequency_hz == 433.92e6
    assert np.abs(back.iq - rec.iq).max() < 1.5 / 128  # int8 rounding only


def test_scan_finds_the_burst_from_a_replay(tmp_path):
    samples = int(0.02 * FS)
    burst = air(samples, tone_hz=3e6, on=slice(samples // 4, samples // 2))
    rec = hackrf.capture(2437e6, seconds=0.02, runner=FakeRadio(np.concatenate([air(SETTLE, seed=1), burst])))
    hackrf.save_sigmf(rec, tmp_path)
    source = live.ReplaySource(tmp_path)
    seen = []
    results = live.scan(source.stops(), source, bank=None, on_result=seen.append)
    assert len(results) == 1 and seen == results
    result = results[0]
    assert result.band == "ism_2400" and not result.classified
    assert result.bursts_found >= 1
    strongest = max(result.bursts, key=lambda b: b["snr_db"])
    assert abs(strongest["center_frequency_hz"] - 2440e6) < 0.2e6
    assert strongest["band"] == "ism_2400"
    assert result.peak_db > 20
    # The tone sits 3 MHz above centre: the right half of the spectrum.
    assert int(np.argmax(result.spectrum_db)) > live.SPECTRUM_BINS // 2


def test_replay_with_no_recordings(tmp_path):
    with pytest.raises(hackrf.HackRFError, match="No saved recordings"):
        live.ReplaySource(tmp_path)


def test_sparkline():
    assert live_cli.sparkline(np.array([0.0, 2.0, 5.0, 20.0, 40.0, 80.0])) == "  ▁▄██"
    # Narrowed: pairs merged, the stronger level kept.
    assert live_cli.sparkline(np.array([0.0, 20.0, 0.0, 0.0, 40.0, 1.0]), width=3) == "▄ █"


def test_cli_once_from_a_replay(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "140")
    rec = hackrf.capture(98e6, seconds=0.01, runner=FakeRadio())
    hackrf.save_sigmf(rec, tmp_path / "saved")
    out = tmp_path / "bursts.jsonl"
    code = live_cli.main(["--replay", str(tmp_path / "saved"), "--no-classify", "--once", "--json", str(out)])
    assert code == 0
    shown = capsys.readouterr().out
    assert "98.000 MHz" in shown and "fm_broadcast" in shown
