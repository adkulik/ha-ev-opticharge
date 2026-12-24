"""Tests of the controller, driven by entity states and time."""

import pytest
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
def home(hass, freezer):
    freezer.move_to("2026-01-15 12:00:00+00:00")
    return Home(hass, freezer)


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
    assert home.limits == [12]
    home.set(LIMIT, 12)
    home.currents(9, 9)
    await home.advance(200)
    assert home.limits == [12]
    # The same value reported again is a new reading.
    await home.advance(10, sensor__charger_power=3680)
    assert home.limits == [12, 15]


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


async def test_nothing_is_sent_without_a_car(home):
    entry = await home.setup(WITH_STATUS)
    home.set(STATUS, "idle")
    home.currents(20, 3)
    await home.advance(120)
    assert home.limits == []
    assert status(entry) == "waiting"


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

    home.set(STATUS, "idle")
    await home.advance(10)
    home.set(STATUS, "unknown")
    await home.advance(120)
    assert home.limits == [12]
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
    await home.advance(170)
    assert home.resume_calls == []
    await home.advance(10)
    assert len(home.resume_calls) == 1
    assert home.resume_calls[0].data == {"entity_id": PAUSE}
    assert home.events == ["overload_paused", "overload_resumed"]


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
