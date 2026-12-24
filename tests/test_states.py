"""Tests for collecting the states a sensor can show."""

from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.ev_opticharge.states import MAX_STATES, async_known_states

SENSOR = "sensor.charger_status"


async def test_the_sensors_own_options_come_first(hass):
    hass.states.async_set(SENSOR, "charging", {"options": ["idle", "charging", "done"]})
    known = await async_known_states(hass, SENSOR)
    assert known.states == ["idle", "charging", "done"]
    assert known.current == "charging"


async def test_a_binary_sensor_offers_on_and_off(hass):
    hass.states.async_set("binary_sensor.car_plugged", "off")
    known = await async_known_states(hass, "binary_sensor.car_plugged")
    assert known.states == ["on", "off"]
    assert known.current == "off"


async def test_the_present_state_is_offered(hass):
    hass.states.async_set(SENSOR, "Paused")
    known = await async_known_states(hass, SENSOR)
    assert known.states == ["Paused"]
    assert known.current == "Paused"


async def test_saved_values_are_kept_at_the_end(hass):
    hass.states.async_set(SENSOR, "Paused")
    known = await async_known_states(hass, SENSOR, saved=["Charging", "Paused"])
    assert known.states == ["Paused", "Charging"]


async def test_states_that_say_nothing_are_never_offered(hass):
    hass.states.async_set(SENSOR, "unavailable", {"options": ["a", "unknown", ""]})
    known = await async_known_states(hass, SENSOR, saved=["unavailable", " ", "b"])
    assert known.states == ["a", "b"]
    assert known.current is None


async def test_a_sensor_that_does_not_exist_offers_only_what_was_saved(hass):
    known = await async_known_states(hass, SENSOR, saved=["Charging"])
    assert known.states == ["Charging"]
    assert known.current is None
    assert known.history_read is False


@pytest.mark.with_recorder
async def test_recorded_states_of_the_last_days_are_offered(hass, freezer):
    freezer.move_to("2026-01-01 12:00:00+00:00")
    hass.states.async_set(SENSOR, "Long ago")
    await async_wait_recording_done(hass)
    freezer.move_to("2026-01-20 12:00:00+00:00")
    for state in ("Ready", "Charging", "unavailable", "Paused", "Ready"):
        hass.states.async_set(SENSOR, state)
        freezer.tick(60)
        await async_wait_recording_done(hass)
    freezer.move_to("2026-01-25 12:00:00+00:00")
    hass.states.async_set(SENSOR, "Waiting")
    await async_wait_recording_done(hass)

    known = await async_known_states(hass, SENSOR)
    assert known.history_read is True
    assert known.current == "Waiting"
    assert known.states[0] == "Waiting"
    assert set(known.states) == {"Waiting", "Ready", "Charging", "Paused"}


async def test_without_a_recorder_the_other_sources_still_work(hass):
    hass.states.async_set(SENSOR, "Paused", {"options": ["Ready", "Paused"]})
    known = await async_known_states(hass, SENSOR)
    assert known.history_read is False
    assert known.states == ["Ready", "Paused"]


@pytest.mark.with_recorder
async def test_a_failing_history_read_is_like_no_recorder(hass):
    hass.states.async_set(SENSOR, "Paused")
    await async_wait_recording_done(hass)
    target = "homeassistant.components.recorder.history.state_changes_during_period"
    with patch(target, side_effect=RuntimeError("database is locked")):
        known = await async_known_states(hass, SENSOR)
    assert known.history_read is False
    assert known.states == ["Paused"]


@pytest.mark.with_recorder
async def test_the_list_is_bounded(hass):
    for number in range(80):
        hass.states.async_set(SENSOR, f"state {number}")
    await async_wait_recording_done(hass)
    known = await async_known_states(hass, SENSOR)
    assert len(known.states) == MAX_STATES == 50


async def test_the_bound_never_drops_the_present_or_the_saved_states(hass):
    options = [f"state {number}" for number in range(60)]
    hass.states.async_set(SENSOR, "Paused", {"options": options})
    known = await async_known_states(hass, SENSOR, saved=["Charging"])
    assert "Paused" in known.states
    assert "Charging" in known.states
    assert len(known.states) == MAX_STATES
