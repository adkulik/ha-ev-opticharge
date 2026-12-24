"""Tests for the per-phase split into house load and charger share."""

from custom_components.ev_opticharge.core import Readings, Settings, phase_split

POWERED = Settings(has_power=True)


def charging(currents, **readings):
    return Readings(
        now=0,
        currents=currents,
        voltages=(230,) * len(currents),
        limit=16,
        charging=True,
        **readings,
    )


def test_three_phases_are_split_by_the_charger_power():
    split = phase_split(POWERED, charging((14, 11, 16), power_w=6210))
    assert split == ((14, 5, 9), (11, 2, 9), (16, 7, 9))


def test_nothing_is_the_chargers_while_not_charging():
    readings = Readings(now=0, currents=(14, 11), limit=16, power_w=6210)
    assert phase_split(POWERED, readings) == ((14, 14, 0), (11, 11, 0))


def test_the_charger_share_is_at_most_the_phase_current():
    split = phase_split(POWERED, charging((5, 12), power_w=4140))
    assert split == ((5, 0, 5), (12, 3, 9))


def test_a_phase_without_a_reading_has_no_split():
    split = phase_split(POWERED, charging((None, 12), power_w=4140))
    assert split == ((None, None, None), (12, 3, 9))


def test_one_phase_gives_one_item():
    assert phase_split(POWERED, charging((14,), power_w=2070)) == ((14, 5, 9),)


def test_without_a_power_sensor_the_limit_is_the_share():
    assert phase_split(Settings(), charging((14, 20))) == ((14, 0, 14), (20, 4, 16))
