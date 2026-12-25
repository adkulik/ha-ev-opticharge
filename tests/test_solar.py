"""Tests of surplus charging through Home Assistant."""

import pytest
from homeassistant.helpers import entity_registry as er

from custom_components.ev_opticharge import const
from tests.home import (
    LIMIT,
    PAUSE,
    POWER,
    STATUS,
    WITH_PAUSE,
    WITH_POWER,
    WITH_STATUS,
    Home,
)
from tests.test_controller import restart, stored

GRID = "sensor.grid_power"
EXPORT = "sensor.grid_export"
WITH_GRID = {const.CONF_GRID_POWER_SENSOR: GRID, const.CONF_SURPLUS_PHASES: 3}
WITH_EXPORT = {const.CONF_GRID_EXPORT_SENSOR: EXPORT}
SWITCH = "switch.ev_opticharge_solar_surplus_charging"
ASSIST = "number.ev_opticharge_grid_assistance"
SENSOR = "sensor.ev_opticharge_status"


@pytest.fixture
async def home(hass, freezer):
    freezer.move_to("2026-06-15 10:00:00+00:00")
    home = Home(hass, freezer)
    await home.mock_services()
    home.set(LIMIT, 6)
    home.set(POWER, 4140, "W")
    home.set(GRID, 4.6, "kW")
    return home


async def setup(home, *extra):
    return await home.setup(WITH_STATUS, WITH_PAUSE, WITH_POWER, WITH_GRID, *extra)


async def paused_for_surplus(home, *extra):
    """Set up a car that is paused because the sun does not shine."""
    entry = await setup(home, *extra)
    await entry.runtime_data.async_set(surplus=True)
    await home.advance(310)
    assert len(home.pause_calls) == 1
    home.set(PAUSE, "off")
    home.set(STATUS, "connected")
    home.set(GRID, 0.5, "kW")
    await home.advance(10)
    return entry


async def test_a_missing_surplus_pauses_and_the_sun_resumes(hass, home):
    await paused_for_surplus(home)
    state = hass.states.get(SENSOR)
    assert state.state == "paused_surplus"
    assert state.attributes["has_surplus"] is True
    assert state.attributes["surplus_needed_kw"] == 4.1
    assert state.attributes["restart_at"] == "2026-06-15T10:15:00+00:00"

    home.set(GRID, -5, "kW")
    await home.advance(570)
    assert home.resume_calls == []
    await home.advance(20)
    assert len(home.resume_calls) == 1
    # The simulated charger does not follow the limits sent to it.
    events = [event for event in home.events if event != "limit_not_applied"]
    assert events == ["surplus_paused", "surplus_resumed"]


async def test_the_controls_exist_only_with_a_grid_sensor(hass, home):
    entry = await setup(home)
    assert hass.states.get(SWITCH).state == "off"
    assert float(hass.states.get(ASSIST).state) == 0
    assert hass.states.get(ASSIST).attributes["max"] == 11

    options = {k: v for k, v in entry.options.items() if k not in WITH_GRID}
    hass.config_entries.async_update_entry(entry, options=options)
    await hass.async_block_till_done()
    assert hass.states.get(SWITCH) is None
    assert hass.states.get(ASSIST) is None
    registry = er.async_get(hass)
    assert registry.async_get(SWITCH) is None
    assert registry.async_get(ASSIST) is None
    assert hass.states.get(SENSOR).attributes["has_surplus"] is False


async def test_removing_the_grid_sensor_ends_a_surplus_pause(hass, home):
    entry = await paused_for_surplus(home)
    options = {k: v for k, v in entry.options.items() if k not in WITH_GRID}
    hass.config_entries.async_update_entry(entry, options=options)
    await hass.async_block_till_done()
    await home.advance(10)
    assert len(home.resume_calls) == 1


@pytest.mark.parametrize(
    ("extra", "states", "net"),
    [
        ({}, {GRID: (-2.5, "kW")}, -2500),
        ({}, {GRID: (300, "W")}, 300),
        ({const.CONF_GRID_INVERTED: True}, {GRID: (2500, "W")}, -2500),
        (WITH_EXPORT, {GRID: (0, "kW"), EXPORT: (1.5, "kW")}, -1500),
        (WITH_EXPORT, {GRID: (0.2, "kW"), EXPORT: (0, "kW")}, 200),
        (WITH_EXPORT, {GRID: (0.2, "kW"), EXPORT: ("unavailable", "kW")}, None),
        ({}, {GRID: ("unknown", "kW")}, None),
        ({}, {GRID: (5, "A")}, None),
    ],
)
async def test_the_grid_power_is_net_import(home, extra, states, net):
    entry = await setup(home, extra)
    for entity_id, (value, unit) in states.items():
        home.set(entity_id, value, unit)
    readings = entry.runtime_data._reader.read(0, paused_at=None)
    assert readings.grid_w == net


async def test_a_surplus_pause_and_the_controls_survive_a_restart(
    hass, home, hass_storage
):
    entry = await paused_for_surplus(home)
    await entry.runtime_data.async_set(grid_assist=1.5)
    await restart(home, entry, downtime=60)
    assert hass.states.get(SENSOR).state == "paused_surplus"
    assert hass.states.get(SWITCH).state == "on"
    assert float(hass.states.get(ASSIST).state) == 1.5
    assert stored(hass_storage, entry)["memory"]["paused_surplus"] is True
    home.set(GRID, -5, "kW")
    await home.advance(290)
    assert home.resume_calls == []
    await home.advance(300)
    assert len(home.resume_calls) == 1


async def test_an_overload_pause_of_an_older_version_is_continued(home, hass_storage):
    entry_id = "older"
    now = 1781517600  # 2026-06-15 10:00 UTC
    hass_storage[f"ev_opticharge.{entry_id}"] = {
        "version": 1,
        "key": f"ev_opticharge.{entry_id}",
        "data": {
            const.CONF_PAUSE_SWITCH: PAUSE,
            const.CONF_LIMIT_ENTITY: LIMIT,
            "memory": {"paused_overload": True, "paused_overload_at": now - 500},
        },
    }
    home.set(PAUSE, "off")
    home.set(STATUS, "connected")
    await home.setup(WITH_STATUS, WITH_PAUSE, entry_id=entry_id)
    await home.advance(90)
    assert home.resume_calls == []
    await home.advance(30)
    assert len(home.resume_calls) == 1


async def test_removing_the_entry_ends_a_surplus_pause(hass, home):
    entry = await paused_for_surplus(home)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert len(home.resume_calls) == 1


async def test_the_minimum_pause_comes_from_the_options(home):
    entry = await setup(home, {const.CONF_MIN_PAUSE: 25})
    assert entry.runtime_data._settings.min_pause == 1500


async def test_missing_grid_power_is_reported(hass, home):
    entry = await setup(home)
    await entry.runtime_data.async_set(surplus=True)
    home.set(GRID, "unavailable")
    await home.advance(80)
    assert hass.states.get(SENSOR).state == "no_data"
    assert home.events == ["no_data"]
    assert home.pause_calls == []
