"""Tests of a charger that cannot be reached, through Home Assistant."""

import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.ev_opticharge import const
from tests.home import (
    LIMIT,
    PAUSE,
    SOC,
    STATUS,
    WITH_PAUSE,
    WITH_SOC,
    WITH_STATUS,
    Home,
)

WITH_OFFLINE = {const.CONF_OFFLINE_STATES: ["Disconnected"]}
SHOWN = "sensor.ev_opticharge_status"


@pytest.fixture
async def home(hass, freezer):
    home = Home(hass, freezer)
    await home.mock_services()
    return home


def shown(home):
    return home.hass.states.get(SHOWN)


async def test_an_offline_state_keeps_the_car_and_the_pause(home):
    home.set(SOC, 80)
    await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC, WITH_OFFLINE)
    assert len(home.pause_calls) == 1
    home.set(STATUS, "connected")
    home.set(PAUSE, "off")
    home.set(LIMIT, 6)
    await home.advance(30)

    home.set(STATUS, "Disconnected")
    home.set(PAUSE, "unavailable")
    await home.advance(70)
    assert shown(home).state == "charger_offline"
    assert shown(home).attributes["connected"] is True

    home.set(STATUS, "connected")
    home.set(PAUSE, "off")
    await home.advance(300)
    assert shown(home).state == "paused_target"
    assert home.resume_calls == []
    assert "charger_offline" in home.events
    assert "charger_online" in home.events


async def test_without_the_setting_the_same_state_means_no_car(home):
    await home.setup(WITH_STATUS)
    home.set(STATUS, "Disconnected")
    await home.advance(70)
    assert shown(home).state == "waiting"


@pytest.mark.parametrize("options", [(), (WITH_STATUS,)], ids=["plain", "status"])
async def test_an_unavailable_limit_counts_without_a_setting(home, options):
    await home.setup(*options)
    home.set(LIMIT, "unavailable")
    home.set(STATUS, "unavailable")
    await home.advance(50)
    assert shown(home).state != "charger_offline"
    await home.advance(20)
    assert shown(home).state == "charger_offline"
    home.set(LIMIT, 6)
    home.set(STATUS, "connected")
    await home.advance(10)
    assert shown(home).state == "monitoring"


async def test_an_offline_state_is_never_learned_as_connected(hass, home):
    async_mock_service(hass, "switch", "turn_off")
    home.set(SOC, 80)
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC, WITH_OFFLINE)
    for _ in range(5):
        home.set(STATUS, "Disconnected")
        await home.advance(20)
        home.set(STATUS, "charging")
        await home.advance(20)
    assert entry.runtime_data.learned_states == ()


async def test_a_known_status_decides_over_an_unavailable_limit(home):
    await home.setup(WITH_STATUS)
    home.set(LIMIT, "unavailable")
    home.set(STATUS, "no car")
    await home.advance(120)
    assert shown(home).state == "waiting"
    assert "charger_offline" not in home.events
