import json

import pytest
from PIL import Image

from matrixd.config import MatrixSettings
from matrixd.display import driver as driver_mod
from matrixd.display import safe
from matrixd.display.driver import EmulatorDriver
from matrixd.display.tee import TeeDriver


class FakePanel:
    width, height = 64, 64

    def __init__(self, cfg=None, user=None):
        self.shown = 0

    def show(self, frame, brightness):
        self.shown += 1

    def clear(self):
        pass

    def close(self):
        pass


class BrokenPanel(FakePanel):
    def show(self, frame, brightness):
        raise RuntimeError("GPIO weg")


def test_panel_starts_and_marker_is_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(driver_mod, "HardwareDriver", FakePanel)
    hw, err = safe.start_hardware(MatrixSettings(), None, tmp_path)
    assert isinstance(hw, FakePanel) and err is None
    assert not (tmp_path / safe.MARKER).exists()


def test_python_error_gives_message_and_no_crash_memory(tmp_path, monkeypatch):
    def boom(cfg, user):
        raise ValueError("unbekannte Belegung")

    monkeypatch.setattr(driver_mod, "HardwareDriver", boom)
    hw, err = safe.start_hardware(MatrixSettings(), None, tmp_path)
    assert hw is None and "unbekannte Belegung" in err
    assert not (tmp_path / safe.MARKER).exists()  # next start tries again


def test_crash_on_last_start_skips_panel_until_settings_change(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(driver_mod, "HardwareDriver", lambda cfg, user: calls.append(cfg) or FakePanel())
    monkeypatch.setattr(safe, "_boot_id", lambda: "boot-1")
    cfg = MatrixSettings()
    # What a start that died inside the C library leaves behind:
    (tmp_path / safe.MARKER).write_text(json.dumps({"settings": __import__("dataclasses").asdict(cfg), "boot": "boot-1"}))

    hw, err = safe.start_hardware(cfg, None, tmp_path)
    assert hw is None and err == safe.CRASHED and not calls

    # new settings (e.g. saved in the web UI) are tried
    hw, err = safe.start_hardware(MatrixSettings(gpio_slowdown=2), None, tmp_path)
    assert hw is not None and err is None and len(calls) == 1


def test_crash_is_retried_after_reboot_and_on_request(tmp_path, monkeypatch):
    monkeypatch.setattr(driver_mod, "HardwareDriver", FakePanel)
    cfg = MatrixSettings()
    marker = {"settings": __import__("dataclasses").asdict(cfg), "boot": "boot-1"}
    (tmp_path / safe.MARKER).write_text(json.dumps(marker))

    monkeypatch.setattr(safe, "_boot_id", lambda: "boot-2")
    assert safe.start_hardware(cfg, None, tmp_path)[0] is not None

    (tmp_path / safe.MARKER).write_text(json.dumps(marker))
    monkeypatch.setattr(safe, "_boot_id", lambda: "boot-1")
    safe.clear_failure(tmp_path)
    assert safe.start_hardware(cfg, None, tmp_path)[0] is not None


def test_panel_error_never_stops_the_preview():
    preview = EmulatorDriver(64, 64)
    errors = []
    tee = TeeDriver(BrokenPanel(), preview, on_error=errors.append)
    frame = Image.new("RGB", (64, 64), (255, 0, 0))
    tee.show(frame, 100)
    tee.show(frame, 100)
    seq, data = preview.snapshot()
    assert seq == 2 and data[:3] == bytes([255, 0, 0])
    assert tee.errors == 2 and len(errors) == 1 and "GPIO weg" in errors[0]
