from matrixd.config import MatrixSettings
from matrixd.display.tuning import family, pi_model, tuned


def test_family():
    assert family("Raspberry Pi 4 Model B Rev 1.5") == "pi4"
    assert family("Raspberry Pi Zero 2 W Rev 1.0") == "zero2"
    assert family("Raspberry Pi Zero W Rev 1.1") == "zero"
    assert family("Raspberry Pi 3 Model B Plus Rev 1.3") == "pi3"
    assert family("Raspberry Pi 5 Model B Rev 1.0") == "pi5"
    assert family("Raspberry Pi Compute Module 4 Rev 1.0") == "pi4"
    assert family("Raspberry Pi Model B Plus Rev 1.2") == "pi1"
    assert family(None) is None and family("Some PC") is None


def test_pi_model_reads_device_tree(tmp_path):
    f = tmp_path / "model"
    f.write_bytes(b"Raspberry Pi Zero 2 W Rev 1.0\x00")
    assert pi_model(f) == "Raspberry Pi Zero 2 W Rev 1.0"
    assert pi_model(tmp_path / "missing") is None


def test_tuned():
    quad = MatrixSettings()  # 128x128, slowdown 4
    cfg, chosen = tuned(quad, "Raspberry Pi 4 Model B Rev 1.5")
    assert cfg == quad and chosen == {"gpio_slowdown": 4}  # the verified Pi 4 setup stays as it is
    single = MatrixSettings(chain_length=1, parallel=1)
    cfg, chosen = tuned(single, "Raspberry Pi Zero 2 W Rev 1.0")
    assert cfg.gpio_slowdown == 3 and cfg.pwm_bits == 11
    cfg, _ = tuned(quad, "Raspberry Pi Zero W Rev 1.1")
    assert cfg.gpio_slowdown == 1 and cfg.pwm_bits == 8
    off = MatrixSettings(auto_tune=False, gpio_slowdown=2)
    assert tuned(off, "Raspberry Pi 4 Model B") == (off, {})
    assert tuned(quad, None) == (quad, {})  # PC: nothing to tune
