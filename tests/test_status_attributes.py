"""Tests of the load picture that the status sensor publishes."""

import json
from pathlib import Path

import pytest

from custom_components.ev_opticharge import const
from custom_components.ev_opticharge.sensor import Status
from tests.home import (
    LIMIT,
    PHASES,
    POWER,
    SOC,
    SOC_ESTIMATE,
    WITH_PAUSE,
    WITH_POWER,
    WITH_SOC,
    WITH_STATUS,
    Home,
)

STATUS_ENTITY = "sensor.ev_opticharge_status"
NAMES = {
    "phases",
    "phase_limit",
    "charger_min",
    "charger_max",
    "limit",
    "soc",
    "connected",
    "charging",
    "has_pause",
    "has_target",
    "has_surplus",
    "surplus_kw",
    "surplus_needed_kw",
    "restart_at",
    "version",
}


@pytest.fixture
async def home(hass, freezer):
    freezer.move_to("2026-01-15 12:00:00+00:00")
    home = Home(hass, freezer)
    await home.mock_services()
    return home


def attributes(hass):
    return hass.states.get(STATUS_ENTITY).attributes


async def test_the_picture_matches_what_the_meter_and_charger_report(hass, home):
    home.currents(14, 11)
    home.set(LIMIT, 9)
    home.set(POWER, 4140, "W")
    home.set(SOC, 61)
    home.set(SOC_ESTIMATE, 64)
    await home.setup(
        WITH_STATUS,
        WITH_PAUSE,
        WITH_POWER,
        WITH_SOC,
        {const.CONF_SOC_ESTIMATE_SENSOR: SOC_ESTIMATE},
    )
    await home.advance(10)
    shown = attributes(hass)
    assert shown["phases"] == [
        {"current": 14.0, "house": 5.0, "charger": 9.0},
        {"current": 11.0, "house": 2.0, "charger": 9.0},
    ]
    assert shown["phase_limit"] == 16
    assert shown["charger_min"] == 6
    assert shown["charger_max"] == 16
    assert shown["limit"] == 9
    assert shown["soc"] == 64
    assert shown["connected"] is True
    assert shown["charging"] is True
    assert shown["has_pause"] is True
    assert shown["has_target"] is True
    manifest = Path("custom_components/ev_opticharge/manifest.json")
    assert shown["version"] == json.loads(manifest.read_text())["version"]
    assert NAMES <= set(shown)


async def test_amperes_are_rounded_to_one_decimal(hass, home):
    home.currents(14.26, 11)
    home.set(POWER, 4000, "W")
    await home.setup(WITH_STATUS, WITH_POWER)
    await home.advance(10)
    first = attributes(hass)["phases"][0]
    assert first == {"current": 14.3, "house": 5.6, "charger": 8.7}


async def test_a_phase_without_a_reading_is_shown_as_unknown(hass, home):
    home.set(PHASES[0], "unknown")
    await home.setup(WITH_STATUS)
    await home.advance(10)
    shown = attributes(hass)
    assert shown["phases"][0] == {"current": None, "house": None, "charger": None}
    assert shown["phases"][1]["current"] == 3
    assert shown["soc"] is None


async def test_one_current_sensor_gives_one_phase(hass, home):
    await home.setup(WITH_STATUS, {const.CONF_CURRENT_SENSORS: PHASES[:1]})
    await home.advance(10)
    assert len(attributes(hass)["phases"]) == 1


async def test_without_a_pause_switch_there_is_no_target(hass, home):
    home.set(SOC, 61)
    await home.setup(WITH_STATUS, WITH_SOC)
    shown = attributes(hass)
    assert shown["has_pause"] is False
    assert shown["has_target"] is False


async def test_without_a_charge_level_there_is_no_target(hass, home):
    await home.setup(WITH_STATUS, WITH_PAUSE)
    shown = attributes(hass)
    assert shown["has_pause"] is True
    assert shown["has_target"] is False


def test_the_picture_is_not_recorded():
    assert Status._unrecorded_attributes == frozenset(NAMES)


async def test_nothing_is_claimed_about_the_car_without_a_status_sensor(hass, home):
    await home.setup(WITH_PAUSE)
    await home.advance(10)
    shown = attributes(hass)
    assert shown["connected"] is None
    assert shown["charging"] is None


async def test_a_failing_picture_does_not_hold_up_the_charger(hass, home, caplog):
    from unittest.mock import patch

    from custom_components.ev_opticharge.controller import Controller

    entry = await home.setup(WITH_STATUS)
    before = dict(attributes(hass))
    home.currents(20, 3)
    with patch.object(Controller, "_view", side_effect=ValueError("broken")):
        await home.advance(30)
    assert home.limits == [12]
    assert attributes(hass)["phases"] == before["phases"]
    assert entry.runtime_data.decision.status == "reducing"
    errors = [r for r in caplog.records if "load picture" in r.message]
    assert len(errors) == 1


async def test_a_negative_power_reading_gives_no_negative_share(hass, home):
    home.currents(5, 5)
    home.set(POWER, -500, "W")
    await home.setup(WITH_STATUS, WITH_POWER)
    await home.advance(10)
    assert attributes(hass)["phases"][0] == {
        "current": 5.0,
        "house": 5.0,
        "charger": 0.0,
    }
