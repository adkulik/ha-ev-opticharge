"""Tests for the house load and the target current."""

import pytest

from custom_components.ev_opticharge.core import (
    Readings,
    Settings,
    house_load,
    target_current,
)


@pytest.mark.parametrize(
    ("settings", "readings", "load", "target"),
    [
        pytest.param(
            Settings(),
            Readings(now=0, currents=(10, 4, 2)),
            10,
            6,
            id="not-charging",
        ),
        pytest.param(
            Settings(has_power=True),
            Readings(
                now=0,
                currents=(16, 6, 6),
                voltages=(230, 230, 230),
                limit=16,
                power_w=11040,
                charging=True,
            ),
            0,
            16,
            id="charger-is-the-whole-load",
        ),
        pytest.param(
            Settings(),
            Readings(now=0, currents=(3, 3, 3)),
            3,
            13,
            id="within-range",
        ),
        pytest.param(
            Settings(phase_limit=25),
            Readings(now=0, currents=(3, 3, 3)),
            3,
            16,
            id="clamped-to-maximum",
        ),
        pytest.param(
            Settings(),
            Readings(now=0, currents=(14, 0, 0)),
            14,
            6,
            id="clamped-to-minimum",
        ),
        pytest.param(
            Settings(has_power=True),
            Readings(now=0, currents=(20,), limit=16, power_w=3680, charging=True),
            4,
            12,
            id="one-phase",
        ),
        pytest.param(
            Settings(has_power=True),
            Readings(now=0, currents=(12, 12, 12), power_w=11040, charging=False),
            12,
            6,
            id="stale-power-ignored-when-not-charging",
        ),
        pytest.param(
            Settings(),
            Readings(now=0, currents=(14, 2, 2), limit=10, charging=True),
            4,
            12,
            id="no-power-sensor-uses-limit",
        ),
        pytest.param(
            Settings(),
            Readings(now=0, currents=(14, 2, 2), limit=10, charging=False),
            14,
            6,
            id="limit-ignored-when-not-charging",
        ),
        pytest.param(
            Settings(),
            Readings(now=0, currents=(14, 2, 2), limit=None, charging=True),
            14,
            6,
            id="unknown-limit-counts-as-no-share",
        ),
        pytest.param(
            Settings(has_power=True),
            Readings(now=0, currents=(14, 2, 2), limit=10, power_w=None, charging=True),
            14,
            6,
            id="unknown-power-counts-as-no-share",
        ),
        pytest.param(
            Settings(),
            Readings(now=0, currents=(10.5, 0, 0)),
            10.5,
            6,
            id="fraction-rounds-down",
        ),
    ],
)
def test_target_current(settings, readings, load, target):
    assert house_load(settings, readings) == pytest.approx(load)
    assert target_current(settings, readings) == target


@pytest.mark.parametrize(
    ("voltages", "load"),
    [
        pytest.param((), 10, id="no-voltage-sensors"),
        pytest.param((None,), 10, id="missing"),
        pytest.param((99,), 10, id="implausibly-low"),
        pytest.param((200,), 8.5, id="measured"),
    ],
)
def test_voltage_used_for_charger_share(voltages, load):
    readings = Readings(
        now=0, currents=(20,), voltages=voltages, power_w=2300, charging=True
    )

    assert house_load(Settings(has_power=True), readings) == pytest.approx(load)


@pytest.mark.parametrize(
    "currents",
    [
        pytest.param((None,), id="only-phase"),
        pytest.param((3, None, 3), id="one-of-three"),
        pytest.param((), id="no-phases"),
    ],
)
def test_missing_current_gives_no_target(currents):
    readings = Readings(now=0, currents=currents)

    assert house_load(Settings(), readings) is None
    assert target_current(Settings(), readings) is None
