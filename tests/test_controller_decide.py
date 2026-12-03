import pytest

from controller.decide import Thresholds, decide

CFG = Thresholds(high=300, low=200, n=2)


def test_default_thresholds_match_spec():
    assert Thresholds() == Thresholds(high=300, low=200, n=2)


@pytest.mark.parametrize(
    "current, recent, expected",
    [
        ("full", [], "full"),                 # no data yet -> keep
        ("full", [450], "full"),              # only one high reading, need n=2
        ("full", [450, 450], "eco"),          # two consecutive highs -> eco
        ("full", [301, 301], "eco"),          # just above HIGH
        ("full", [300, 450], "full"),         # 300 is not ABOVE 300
        ("full", [450, 250], "full"),         # last reading not high -> keep
        ("full", [100, 100], "full"),         # already full
        ("eco", [100], "eco"),                # one low reading is not enough
        ("eco", [100, 100], "full"),          # two consecutive lows -> back to full
        ("eco", [199, 199], "full"),
        ("eco", [200, 150], "eco"),           # 200 is not BELOW 200
        ("eco", [250, 250], "eco"),           # hysteresis band 200..300 keeps eco
        ("full", [250, 250], "full"),         # ...and keeps full
        ("eco", [450, 450], "eco"),           # already eco
        ("eco", [450, 100, 100], "full"),     # only the last n readings count
    ],
)
def test_decide(current, recent, expected):
    assert decide(current, recent, CFG) == expected
