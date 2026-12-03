import pytest

from carbon_signal.profile import HIGH, LOW, Signal, scripted_intensity


def test_scripted_day_starts_low_then_goes_high():
    # phase_s=180: 0..180 s is the low (clean) phase, 180..360 s the high (dirty) phase.
    assert scripted_intensity(10, phase_s=180) == pytest.approx(LOW, abs=30)
    assert scripted_intensity(200, phase_s=180) == pytest.approx(HIGH, abs=30)
    assert scripted_intensity(370, phase_s=180) == pytest.approx(LOW, abs=30)  # next "day" starts low again


def test_scripted_intensity_is_never_negative():
    assert scripted_intensity(10, low=0, noise=-50) == 0


def test_spike_is_manual_and_survives_ticks():
    s = Signal(phase_s=180)
    s.spike()
    assert s.mode == "manual" and s.value == HIGH
    s.tick(10)  # 10 s is a low phase in scripted mode, but manual mode wins
    assert s.value == HIGH


def test_clean_and_set():
    s = Signal()
    s.clean()
    assert (s.mode, s.value) == ("manual", LOW)
    s.set(320)
    assert (s.mode, s.value) == ("manual", 320)


def test_set_rejects_negative():
    with pytest.raises(ValueError):
        Signal().set(-5)


def test_auto_goes_back_to_scripted():
    s = Signal(phase_s=180)
    s.spike()
    s.auto()
    assert s.mode == "scripted"
    s.tick(10)
    assert s.value == pytest.approx(LOW, abs=30)
