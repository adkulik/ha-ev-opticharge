"""Tests of the entities."""

import json
from pathlib import Path

import pytest
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import async_capture_events

from tests.home import (
    LIMIT,
    SOC,
    WITH_PAUSE,
    WITH_SOC,
    WITH_STATUS,
    Home,
)

ENTITIES = {
    "dynamic_limit": "switch.ev_opticharge_dynamic_limit",
    "charge_to_target": "switch.ev_opticharge_charge_to_target",
    "charge_target": "number.ev_opticharge_charge_target",
    "use_window": "switch.ev_opticharge_use_time_window",
    "window_start": "time.ev_opticharge_window_start",
    "window_end": "time.ev_opticharge_window_end",
    "target_current": "sensor.ev_opticharge_target_current",
    "status": "sensor.ev_opticharge_status",
    "overload": "binary_sensor.ev_opticharge_overload",
}
# Only there when surplus charging is set up.
SURPLUS_ENTITIES = {
    "surplus_charging": "switch.ev_opticharge_solar_surplus_charging",
    "grid_assist": "number.ev_opticharge_grid_assistance",
}


@pytest.fixture
def home(hass, freezer):
    """A home where the services of the entities under test are the real ones."""
    freezer.move_to("2026-01-15 12:00:00+00:00")
    return Home(hass, freezer)


def value(home, key):
    """Return the state of one of the integration's entities."""
    return home.hass.states.get(ENTITIES[key]).state


async def call(home, service, key, **data):
    """Call a service on one of the integration's entities."""
    domain, name = service.split(".")
    await home.hass.services.async_call(
        domain, name, {"entity_id": ENTITIES[key], **data}, blocking=True
    )
    await home.hass.async_block_till_done()


async def test_entities_have_unique_ids_and_one_device(hass, home):
    entry = await home.setup()
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert {item.unique_id: item.entity_id for item in entries} == {
        f"{entry.entry_id}_{key}": entity_id for key, entity_id in ENTITIES.items()
    }
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert [device.name for device in devices] == ["EV OptiCharge"]
    assert {item.device_id for item in entries} == {devices[0].id}


async def test_sensors_follow_the_controller(home):
    await home.setup(WITH_STATUS)
    assert value(home, "status") == "monitoring"
    assert value(home, "target_current") == "16"
    assert value(home, "overload") == "off"

    home.currents(20, 3)
    home.set(LIMIT, 10)
    await home.advance(10)
    assert value(home, "overload") == "on"
    assert value(home, "target_current") == "6"
    await home.advance(20)
    assert value(home, "status") == "reducing"

    home.currents("unknown", 3)
    await home.advance(10)
    assert value(home, "target_current") == "unknown"


async def test_status_is_an_enum_with_all_values(home):
    await home.setup(WITH_STATUS)
    attributes = home.hass.states.get(ENTITIES["status"]).attributes
    assert attributes["device_class"] == "enum"
    assert attributes["options"] == [
        "off",
        "monitoring",
        "reducing",
        "waiting",
        "paused_overload",
        "paused_target",
        "paused_surplus",
        "no_data",
        "charger_offline",
    ]


async def test_defaults(home):
    await home.setup(WITH_STATUS)
    assert value(home, "dynamic_limit") == "on"
    assert value(home, "charge_to_target") == "on"
    assert float(value(home, "charge_target")) == 80
    assert value(home, "use_window") == "off"
    assert value(home, "window_start") == "22:00:00"
    assert value(home, "window_end") == "06:00:00"


async def test_dynamic_limit_switch_sets_the_minimum(home):
    await home.setup(WITH_STATUS)
    calls = async_capture_events(home.hass, EVENT_CALL_SERVICE)
    await call(home, "switch.turn_off", "dynamic_limit")
    assert value(home, "dynamic_limit") == "off"
    assert value(home, "status") == "off"
    assert [
        event.data["service_data"]
        for event in calls
        if event.data["service"] == "set_value"
    ] == [{"entity_id": LIMIT, "value": 6}]

    await call(home, "switch.turn_on", "dynamic_limit")
    assert value(home, "dynamic_limit") == "on"
    assert value(home, "status") == "monitoring"


async def test_charge_target_and_its_switch(home):
    home.set(SOC, 70)
    await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    await call(home, "number.set_value", "charge_target", value=70)
    assert float(value(home, "charge_target")) == 70
    assert value(home, "status") == "paused_target"

    await call(home, "switch.turn_off", "charge_to_target")
    assert value(home, "charge_to_target") == "off"
    assert value(home, "status") == "monitoring"

    # A full battery switches it back on.
    home.set(SOC, 100)
    await home.advance(10)
    assert value(home, "charge_to_target") == "on"


async def test_window_entities(home):
    await home.hass.config.async_set_time_zone("Europe/Berlin")
    await home.setup(WITH_STATUS)
    await call(home, "switch.turn_off", "dynamic_limit")
    await call(home, "time.set_value", "window_start", time="13:00:20")
    await call(home, "time.set_value", "window_end", time="13:00:40")
    await call(home, "switch.turn_on", "use_window")
    assert value(home, "window_start") == "13:00:20"
    assert value(home, "window_end") == "13:00:40"
    assert value(home, "use_window") == "on"

    await home.advance(20)
    assert value(home, "dynamic_limit") == "on"
    await home.advance(20)
    assert value(home, "dynamic_limit") == "off"


async def test_entities_are_removed_from_an_unloaded_entry(home):
    entry = await home.setup(WITH_STATUS)
    assert await home.hass.config_entries.async_unload(entry.entry_id)
    assert value(home, "status") == "unavailable"


def test_texts_and_icons_cover_every_entity():
    folder = Path("custom_components/ev_opticharge")
    strings = json.loads((folder / "strings.json").read_text())
    english = json.loads((folder / "translations/en.json").read_text())
    icons = json.loads((folder / "icons.json").read_text())
    expected = {}
    for key, entity_id in (ENTITIES | SURPLUS_ENTITIES).items():
        expected.setdefault(entity_id.split(".")[0], set()).add(key)
    assert english == strings
    for texts in (strings["entity"], icons["entity"]):
        assert {domain: set(items) for domain, items in texts.items()} == expected
