"""Tests of the controller, driven by entity states and time."""

from datetime import time
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntries, ConfigEntryState
from homeassistant.exceptions import HomeAssistantError
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.ev_opticharge import const
from tests.home import (
    CAR_STATE,
    LIMIT,
    PAUSE,
    PHASES,
    POWER,
    SOC,
    SOC_ESTIMATE,
    STATUS,
    WITH_PAUSE,
    WITH_POWER,
    WITH_SOC,
    WITH_STATUS,
    Home,
)


@pytest.fixture
async def home(hass, freezer):
    freezer.move_to("2026-01-15 12:00:00+00:00")
    home = Home(hass, freezer)
    await home.mock_services()
    return home


def status(entry):
    return entry.runtime_data.decision.status


async def pause_for_overload(home):
    """Bring a charger at its minimum into an overload pause."""
    home.set(LIMIT, 6)
    home.currents(20, 3)
    await home.advance(40)
    assert len(home.pause_calls) == 1
    home.set(PAUSE, "off")
    home.set(STATUS, "connected")


# Load regulation


async def test_lasting_overload_lowers_the_limit(home):
    await home.setup(WITH_STATUS)
    home.currents(20, 3)
    await home.advance(20)
    assert home.limits == []
    await home.advance(10)
    assert home.limits == [12]


async def test_one_current_sensor_regulates(home):
    entry = await home.setup(WITH_STATUS, {const.CONF_CURRENT_SENSORS: PHASES[:1]})
    # The share of the charger is its full current: 14 A less 10 A is 4 A of load.
    home.currents(14)
    home.set(LIMIT, 10)
    await home.advance(10)
    assert entry.runtime_data.decision.target == 12
    home.currents(20)
    await home.advance(30)
    assert home.limits == [6]


async def test_limit_is_raised_with_room_and_a_fresh_power_reading(home):
    home.set(LIMIT, 8)
    home.currents(11, 11)
    await home.setup(WITH_STATUS, WITH_POWER)
    # 8 A on each of the two phases, so 3 A of house load.
    await home.advance(60, sensor__charger_power=3680)
    assert home.limits == []
    await home.advance(10, sensor__charger_power=3680)
    assert home.limits == [13]


async def test_power_that_no_longer_reports_is_not_used_for_a_raise(home):
    await home.setup(WITH_STATUS, WITH_POWER)
    home.set(POWER, 3680)
    home.currents(20, 3)
    await home.advance(30)
    assert home.limits == [6]
    home.set(LIMIT, 6)
    home.currents(9, 9)
    await home.advance(200)
    assert home.limits == [6]
    # The same value reported again is a new reading.
    await home.advance(10, sensor__charger_power=3680)
    assert home.limits == [6, 15]


async def test_power_in_kilowatts_is_converted(home):
    entry = await home.setup(WITH_STATUS, WITH_POWER)
    home.set(LIMIT, 8)
    home.currents(11, 11)
    home.set(POWER, 3.68, "kW")
    await home.advance(10)
    assert entry.runtime_data.decision.target == 13


async def test_voltage_sensor_is_used_for_the_share(home):
    entry = await home.setup(
        WITH_STATUS, WITH_POWER, {const.CONF_VOLTAGE_SENSORS: ["sensor.voltage"]}
    )
    home.currents(11, 3)
    home.set(POWER, 3200)
    home.set("sensor.voltage", 200)
    await home.advance(10)
    assert entry.runtime_data.decision.target == 13


async def test_limit_changed_by_hand_is_adopted(home):
    await home.setup(WITH_STATUS)
    home.set(LIMIT, 10)
    home.currents(13, 13)
    await home.advance(110)
    assert home.limits == []
    await home.advance(20)
    assert home.limits == [13]


async def test_limit_that_is_not_applied_is_sent_again(home):
    await home.setup(WITH_STATUS)
    home.currents(20, 3)
    await home.advance(30)
    home.currents(16, 3)
    await home.advance(120)
    assert home.limits == [12, 12]
    assert home.events == ["limit_not_applied"]


async def test_charger_is_held_at_the_minimum_without_a_car(home):
    entry = await home.setup(WITH_STATUS)
    home.set(STATUS, "idle")
    await home.advance(10)
    assert home.limits == [6]
    home.set(LIMIT, 6)
    await home.advance(300)
    assert home.limits == [6]
    assert status(entry) == "waiting"


async def set_clock_back(home, entry, seconds):
    """Set the clock back by half an hour and run for some time.

    The controller is called directly, as the frozen clock also drives the timer.
    """
    home.freezer.tick(-1800)
    for _ in range(seconds // 10):
        home.freezer.tick(10)
        await entry.runtime_data.async_set()
    await home.hass.async_block_till_done()


async def test_clock_set_back_does_not_hold_up_the_regulation(home):
    entry = await home.setup(WITH_STATUS)
    home.currents(20, 3)
    await home.advance(10)
    assert home.limits == []
    await set_clock_back(home, entry, 30)
    assert home.limits == [12]


async def test_clock_set_back_does_not_hold_up_a_pause(home):
    home.set(LIMIT, 6)
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    home.currents(20, 3)
    await home.advance(20)
    await set_clock_back(home, entry, 40)
    assert len(home.pause_calls) == 1


# Missing data


@pytest.mark.parametrize("value", ["unknown", "unavailable", "offline", "nan", "inf"])
async def test_missing_current_leads_to_the_minimum(home, value):
    entry = await home.setup(WITH_STATUS)
    home.currents(3, value)
    await home.advance(60)
    assert home.limits == []
    await home.advance(10)
    assert home.limits == [6]
    assert status(entry) == "no_data"
    assert home.event_data == [{"type": "no_data", "entry_id": entry.entry_id}]

    home.currents(3, 3)
    await home.advance(10)
    assert home.events == ["no_data", "data_restored"]


async def test_removed_current_sensor_is_missing(hass, home):
    entry = await home.setup(WITH_STATUS)
    hass.states.async_remove(PHASES[0])
    await home.advance(70)
    assert home.limits == [6]
    assert status(entry) == "no_data"


async def test_reading_in_an_unsuitable_unit_is_missing(home):
    entry = await home.setup(WITH_STATUS)
    home.set(PHASES[0], 3, "W")
    await home.advance(70)
    assert status(entry) == "no_data"


async def test_unavailable_status_keeps_the_last_known_one(home):
    entry = await home.setup(WITH_STATUS)
    home.set(STATUS, "unavailable")
    home.currents(20, 3)
    await home.advance(30)
    assert home.limits == [12]

    home.set(LIMIT, 12)
    home.set(STATUS, "idle")
    await home.advance(10)
    home.set(LIMIT, 6)
    home.set(STATUS, "unknown")
    home.currents(3, 3)
    await home.advance(300)
    assert home.limits == [12, 6]
    assert status(entry) == "waiting"


async def test_never_known_status_does_not_raise_the_limit(home):
    home.set(STATUS, "unavailable")
    home.set(LIMIT, 8)
    home.currents(12, 3)
    entry = await home.setup(WITH_STATUS)
    await home.advance(200)
    assert set(home.limits) <= {6}
    assert status(entry) == "monitoring"


async def test_never_known_status_still_pauses_an_overload(home):
    home.set(STATUS, "unavailable")
    home.set(LIMIT, 6)
    home.currents(20, 3)
    await home.setup(WITH_STATUS, WITH_PAUSE)
    await home.advance(40)
    assert len(home.pause_calls) == 1


async def test_without_a_status_sensor_a_charging_car_is_assumed(home):
    home.set(LIMIT, 6)
    # States that were saved without their sensor have no meaning.
    await home.setup(WITH_PAUSE, {const.CONF_CONNECTED_STATES: ["connected"]})
    home.currents(20, 3)
    await home.advance(40)
    assert len(home.pause_calls) == 1


# Pausing


async def test_overload_at_the_minimum_pauses_and_resumes(home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await pause_for_overload(home)
    assert home.pause_calls[0].data == {"entity_id": PAUSE}
    assert status(entry) == "paused_overload"

    home.currents(3, 3)
    await home.advance(590)
    assert home.resume_calls == []
    await home.advance(10)
    assert len(home.resume_calls) == 1
    assert home.resume_calls[0].data == {"entity_id": PAUSE}
    # The simulated charger does not follow the limits sent to it.
    events = [event for event in home.events if event != "limit_not_applied"]
    assert events == ["overload_paused", "overload_resumed"]


async def test_limit_is_not_raised_while_paused_without_status_and_power(home):
    home.set(LIMIT, 6)
    home.currents(21, 3)
    entry = await home.setup(WITH_PAUSE)
    await home.advance(40)
    assert len(home.pause_calls) == 1
    home.set(PAUSE, "off")
    home.currents(15, 3)
    for _ in range(60):
        await home.advance(10)
        if home.limits:
            home.set(LIMIT, home.limits[-1])
    assert set(home.limits) <= {6}
    assert status(entry) == "paused_overload"

    home.currents(9, 3)
    await home.advance(120)
    assert home.resume_calls == []
    await home.advance(10)
    assert len(home.resume_calls) == 1


async def test_reaching_the_target_pauses(home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    home.set(SOC, 79)
    await home.advance(10)
    assert home.pause_calls == []
    home.set(SOC, 80)
    await home.advance(10)
    assert len(home.pause_calls) == 1
    assert status(entry) == "paused_target"
    assert home.events == ["target_reached"]


async def test_estimated_state_of_charge_pauses(home):
    await home.setup(
        WITH_STATUS,
        WITH_PAUSE,
        WITH_SOC,
        {const.CONF_SOC_ESTIMATE_SENSOR: SOC_ESTIMATE},
    )
    home.set(SOC, 60)
    home.set(SOC_ESTIMATE, 80.4)
    await home.advance(10)
    assert len(home.pause_calls) == 1


async def test_pause_by_someone_else_after_unplugging_is_not_resumed(home):
    home.set(SOC, 80)
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    assert len(home.pause_calls) == 1
    home.set(PAUSE, "off")
    home.set(STATUS, "connected")
    await home.advance(10)

    home.set(PAUSE, "unavailable")
    home.set(STATUS, "idle")
    await home.advance(3600)
    home.set(SOC, 50)
    home.set(PAUSE, "off")
    home.set(STATUS, "connected")
    await home.advance(600)
    assert home.resume_calls == []
    assert status(entry) == "monitoring"


async def test_pause_by_someone_else_soon_after_a_resume_is_resumed_once(home):
    home.set(SOC, 80)
    await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    assert len(home.pause_calls) == 1
    home.set(PAUSE, "off")
    home.set(STATUS, "idle")
    await home.advance(10)
    assert len(home.resume_calls) == 1

    home.set(PAUSE, "on")
    await home.advance(80)
    home.set(PAUSE, "off")  # by someone else
    await home.advance(10)
    assert len(home.resume_calls) == 2
    home.set(PAUSE, "on")
    await home.advance(10)
    home.set(PAUSE, "off")
    await home.advance(600)
    assert len(home.resume_calls) == 2


async def test_missing_state_of_charge_does_not_pause(home):
    await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    home.set(SOC, "unavailable")
    await home.advance(120)
    assert home.pause_calls == []


async def test_car_that_is_not_charging_is_not_paused_at_the_target(home):
    car_state = {
        const.CONF_CAR_STATE_SENSOR: CAR_STATE,
        const.CONF_CAR_CHARGING_STATES: ["in_progress"],
    }
    home.set(CAR_STATE, "done")
    home.set(SOC, 90)
    await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC, car_state)
    await home.advance(10)
    assert home.pause_calls == []
    home.set(CAR_STATE, "in_progress")
    await home.advance(10)
    assert len(home.pause_calls) == 1


async def test_charging_to_target_off_resumes_and_is_reset_when_full(home):
    home.set(SOC, 85)
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    controller = entry.runtime_data
    assert len(home.pause_calls) == 1
    home.set(PAUSE, "off")

    await controller.async_set(to_target=False)
    await home.hass.async_block_till_done()
    assert len(home.resume_calls) == 1
    home.set(PAUSE, "on")
    await home.advance(10)
    home.set(SOC, 100)
    await home.advance(10)
    assert controller.to_target is True
    assert home.events == ["target_reached", "target_reset"]


# User-set values and failing services


async def test_turning_the_dynamic_limit_off_sets_the_minimum(home):
    entry = await home.setup(WITH_STATUS)
    await entry.runtime_data.async_set(enabled=False)
    await home.hass.async_block_till_done()
    assert home.limits == [6]
    assert status(entry) == "off"


async def test_failing_service_is_logged_once_and_repeated(hass, home, caplog):
    home.limit_calls = async_mock_service(
        hass, "number", "set_value", raise_exception=HomeAssistantError("cloud down")
    )
    entry = await home.setup(WITH_STATUS)
    home.currents(3, "unknown")
    await home.advance(70)
    assert home.limits == [6]
    await home.advance(250)
    assert home.limits == [6, 6, 6]
    assert caplog.text.count("cloud down") == 1
    assert status(entry) == "no_data"


async def test_failing_limit_does_not_keep_the_charger_from_pausing(hass, home):
    async_mock_service(
        hass, "number", "set_value", raise_exception=ValueError("no connection")
    )
    await home.setup(WITH_STATUS, WITH_PAUSE)
    home.currents(20, 3)
    await home.advance(300)
    assert len(home.pause_calls) >= 1


# Restart


def stored(hass_storage, entry):
    """Return what is stored for an entry."""
    return hass_storage[f"ev_opticharge.{entry.entry_id}"]["data"]


async def restart(home, entry, downtime=0):
    """Unload the entry and set it up again after some time."""
    assert await home.hass.config_entries.async_unload(entry.entry_id)
    home.freezer.tick(downtime)
    assert await home.hass.config_entries.async_setup(entry.entry_id)
    await home.hass.async_block_till_done()


async def test_overload_pause_survives_a_restart(home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await pause_for_overload(home)
    home.currents(3, 3)
    await home.advance(10)

    await restart(home, entry, downtime=3600)
    assert status(entry) == "paused_overload"
    # The time without control does not count as time with room.
    await home.advance(110)
    assert home.resume_calls == []
    await home.advance(10)
    assert len(home.resume_calls) == 1
    assert home.events == ["overload_paused", "overload_resumed"]


async def test_downtime_does_not_count_as_a_stable_target(home):
    home.set(LIMIT, 10)
    home.currents(13, 13)
    entry = await home.setup(WITH_STATUS)
    await home.advance(10)
    await restart(home, entry, downtime=3600)
    await home.advance(50)
    assert home.limits == []
    await home.advance(10)
    assert home.limits == [13]


async def test_user_values_survive_a_restart(home):
    entry = await home.setup(WITH_STATUS)
    values = {
        "enabled": False,
        "to_target": False,
        "target_soc": 65.0,
        "use_window": True,
        "window_start": time(21, 30),
        "window_end": time(5, 15),
    }
    await entry.runtime_data.async_set(**values)
    await restart(home, entry)
    controller = entry.runtime_data
    assert {name: getattr(controller, name) for name in values} == values


async def test_changes_are_stored_without_a_regular_stop(home, hass_storage):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await pause_for_overload(home)
    await home.advance(10)
    assert stored(hass_storage, entry)["memory"]["paused_overload"] is True


async def test_passing_time_alone_is_not_stored(home, hass_storage):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await home.advance(200)
    before = stored(hass_storage, entry)
    await home.advance(300)
    assert stored(hass_storage, entry) is before


async def test_state_is_stored_when_home_assistant_stops(hass, home, hass_storage):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await home.advance(200)
    before = stored(hass_storage, entry)["memory"]["allowed_for"]
    await hass.async_stop(force=True)
    assert stored(hass_storage, entry)["memory"]["allowed_for"] > before


async def test_damaged_storage_is_repaired(home, hass_storage):
    far_future = 9e9
    hass_storage["ev_opticharge.damaged"] = {
        "version": 1,
        "key": "ev_opticharge.damaged",
        "data": {
            "enabled": "yes",
            "target_soc": 900,
            "window_start": "25:00",
            "window_end": 7,
            "window_checked": "noon",
            "memory": {
                "set_value": 12,
                "set_at": None,
                "paused_overload": True,
                "paused_overload_at": None,
                "pause_request": True,
                "pause_request_at": "x",
                "wanted": 13,
                "wanted_since": None,
                "reduced_at": far_future,
                "allowed_for": None,
                "removed_field": 1,
            },
        },
    }
    home.set(PAUSE, "off")
    home.set(STATUS, "connected")
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, entry_id="damaged")
    controller = entry.runtime_data
    assert controller.enabled is True
    assert controller.target_soc == 80
    assert status(entry) == "paused_overload"
    # A pause that began at an unknown time starts over.
    await home.advance(590)
    assert home.resume_calls == []
    await home.advance(10)
    assert len(home.resume_calls) == 1

    # A time in the future does not hold up the regulation.
    home.set(PAUSE, "on")
    home.set(STATUS, "charging")
    home.set(LIMIT, 12)
    home.currents(20, 3)
    before = len(home.limits)
    await home.advance(30)
    assert home.limits[before:] == [8]


@pytest.mark.parametrize(
    "content",
    [
        {"version": 1, "data": {"memory": None}},
        {"version": 1, "data": {"memory": 5}},
        {"version": 1, "data": ["memory"]},
        {"version": 99, "data": {"memory": {}}},
    ],
)
async def test_unusable_storage_does_not_stop_the_regulation(
    home, hass_storage, content
):
    key = "ev_opticharge.damaged"
    hass_storage[key] = {"key": key, **content}
    entry = await home.setup(WITH_STATUS, entry_id="damaged")
    assert entry.state is ConfigEntryState.LOADED
    home.currents(20, 3)
    await home.advance(30)
    assert home.limits == [12]


async def test_failed_setup_leaves_no_tick_running(home):
    with (
        patch.object(
            ConfigEntries, "async_forward_entry_setups", side_effect=ValueError
        ),
        pytest.raises(AssertionError),
    ):
        await home.setup(WITH_STATUS)
    home.currents(20, 3)
    await home.advance(60)
    assert home.limits == []


# A pause belongs to the switch it was made with

OTHER_SWITCH = "switch.other_charger_charging"


async def change_options(home, entry, remove=(), **changes):
    """Change the options, which reloads the entry."""
    options = {key: val for key, val in entry.options.items() if key not in remove}
    home.hass.config_entries.async_update_entry(entry, options={**options, **changes})
    await home.hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


def resumed(home):
    """Return the switches that were told to resume."""
    return [call.data["entity_id"] for call in home.resume_calls]


async def test_replaced_pause_switch_is_released(home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await pause_for_overload(home)
    home.set(OTHER_SWITCH, "off")  # by someone else
    await change_options(home, entry, pause_switch=OTHER_SWITCH)
    assert resumed(home) == [PAUSE]
    assert status(entry) != "paused_overload"
    home.currents(3, 3)
    await home.advance(600)
    assert resumed(home) == [PAUSE]


async def test_removed_pause_switch_is_released(home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await pause_for_overload(home)
    await change_options(home, entry, remove=[const.CONF_PAUSE_SWITCH])
    assert resumed(home) == [PAUSE]
    await home.advance(600)
    assert resumed(home) == [PAUSE]


async def test_changing_other_options_keeps_the_pause(home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await pause_for_overload(home)
    await change_options(home, entry, phase_limit=17)
    assert resumed(home) == []
    assert status(entry) == "paused_overload"


async def test_removing_the_entry_ends_its_pause(hass, home, hass_storage):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await pause_for_overload(home)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert resumed(home) == []
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert resumed(home) == [PAUSE]
    assert f"ev_opticharge.{entry.entry_id}" not in hass_storage


async def test_removing_the_entry_removes_storage_when_the_resume_fails(
    hass, home, hass_storage, caplog
):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await pause_for_overload(home)
    async_mock_service(
        hass, "switch", "turn_on", raise_exception=HomeAssistantError("cloud down")
    )
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert "cloud down" in caplog.text
    assert f"ev_opticharge.{entry.entry_id}" not in hass_storage


async def test_pause_of_someone_else_is_left_alone(hass, home):
    home.set(PAUSE, "off")
    entry = await home.setup(WITH_STATUS, WITH_PAUSE)
    await home.advance(10)
    await change_options(home, entry, pause_switch=OTHER_SWITCH)
    await change_options(home, entry, pause_switch=PAUSE)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert resumed(home) == []


async def test_replaced_limit_entity_starts_without_the_old_limit(home):
    entry = await home.setup(WITH_STATUS)
    home.currents(20, 3)
    await home.advance(30)
    assert home.limits == [12]  # never applied
    home.currents(3, 3)
    home.set("number.other_limit", 16)
    await change_options(home, entry, limit_entity="number.other_limit")
    await home.advance(200)
    assert len(home.limit_calls) == 1
    assert home.events == []


async def test_removing_an_entry_removes_its_storage(hass, home, hass_storage):
    entry = await home.setup(WITH_STATUS)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert f"ev_opticharge.{entry.entry_id}" not in hass_storage


# Time window; the times are local


@pytest.fixture
async def evening(hass, home):
    """Start shortly before 22:00 in a time zone that is not UTC."""
    await hass.config.async_set_time_zone("Europe/Berlin")
    home.freezer.move_to("2026-01-15 20:59:30+00:00")
    return home


WINDOW = {"use_window": True, "window_start": time(22), "window_end": time(6)}


async def test_window_switches_the_dynamic_limit(evening):
    entry = await evening.setup(WITH_STATUS)
    controller = entry.runtime_data
    await controller.async_set(enabled=False, **WINDOW)
    await evening.advance(20)
    assert controller.enabled is False
    await evening.advance(10)
    assert controller.enabled is True

    evening.freezer.move_to("2026-01-16 04:59:50+00:00")
    await evening.advance(0)
    await controller.async_set()
    assert controller.enabled is True
    await evening.advance(10)
    assert controller.enabled is False


async def test_manual_change_takes_over_from_the_window(evening):
    entry = await evening.setup(WITH_STATUS)
    controller = entry.runtime_data
    await controller.async_set(enabled=False, **WINDOW)
    await evening.advance(30)
    await controller.async_set(enabled=False)
    await controller.async_set(enabled=True)
    evening.freezer.move_to("2026-01-16 04:59:50+00:00")
    await controller.async_set()
    await evening.advance(20)
    assert controller.enabled is True


async def test_manual_change_right_after_a_boundary_is_kept(evening):
    entry = await evening.setup(WITH_STATUS)
    controller = entry.runtime_data
    await controller.async_set(enabled=False, **WINDOW)
    await evening.advance(20)
    # The start of the window passes between two ticks.
    evening.freezer.tick(12)
    await controller.async_set(enabled=False)
    await evening.advance(10)
    assert controller.enabled is False


async def test_boundary_missed_during_a_restart_is_applied(evening):
    entry = await evening.setup(WITH_STATUS)
    await entry.runtime_data.async_set(enabled=False, **WINDOW)
    await restart(evening, entry, downtime=3600)
    assert entry.runtime_data.enabled is True


async def test_boundary_missed_long_ago_is_skipped(evening):
    entry = await evening.setup(WITH_STATUS)
    await entry.runtime_data.async_set(enabled=False, **WINDOW)
    await restart(evening, entry, downtime=26 * 3600)
    assert entry.runtime_data.enabled is False


async def test_window_check_is_stored_from_time_to_time(evening, hass_storage):
    entry = await evening.setup(WITH_STATUS)
    await entry.runtime_data.async_set(**WINDOW)
    await evening.advance(3700)
    checked = stored(hass_storage, entry)["window_checked"]
    assert evening.freezer().timestamp() - checked < 3600
