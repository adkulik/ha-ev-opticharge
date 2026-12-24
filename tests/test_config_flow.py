"""Tests of the setup and options flow."""

from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ev_opticharge.const import (
    CONF_CAR_CHARGING_STATES,
    CONF_CAR_STATE_SENSOR,
    CONF_CHARGER_MAX,
    CONF_CHARGER_MIN,
    CONF_CHARGING_STATES,
    CONF_CONNECTED_STATES,
    CONF_CURRENT_SENSORS,
    CONF_LIMIT_ENTITY,
    CONF_PAUSE_SWITCH,
    CONF_PHASE_LIMIT,
    CONF_POWER_SENSOR,
    CONF_STATUS_SENSOR,
    CONF_VOLTAGE_SENSORS,
    DOMAIN,
)

CURRENTS = ["sensor.phase_1_current", "sensor.phase_2_current"]
LIMIT = "number.charger_limit"
OTHER_LIMIT = "number.other_charger_limit"
REQUIRED = {CONF_CURRENT_SENSORS: CURRENTS, CONF_LIMIT_ENTITY: LIMIT}
RANGE = {CONF_CHARGER_MIN: 6, CONF_CHARGER_MAX: 16}
OPTIONS = {**REQUIRED, CONF_PHASE_LIMIT: 16, **RANGE}


@pytest.fixture(autouse=True)
def charger_limit(hass):
    """Give the charger limit entity a range."""
    hass.states.async_set(LIMIT, "16", {"min": 8.0, "max": 32.0})


async def start(hass, user_input):
    """Start the user flow and submit its first step."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return await submit(hass, result, user_input)


async def submit(hass, result, user_input):
    """Submit a step of the user flow."""
    return await hass.config_entries.flow.async_configure(result["flow_id"], user_input)


async def submit_options(hass, result, user_input):
    """Submit a step of the options flow."""
    return await hass.config_entries.options.async_configure(
        result["flow_id"], user_input
    )


def suggested(result):
    """Return the suggested values of a form."""
    return {
        key.schema: key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }


async def add_entry(hass, options=OPTIONS):
    """Add and set up a configured entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="EV OptiCharge",
        data={},
        options=options,
        unique_id=options[CONF_LIMIT_ENTITY],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_user_flow_with_required_fields(hass):
    result = await start(hass, REQUIRED)
    assert result["step_id"] == "charger"
    assert suggested(result) == {CONF_CHARGER_MIN: 8, CONF_CHARGER_MAX: 32}

    result = await submit(hass, result, RANGE)
    assert result["step_id"] == "optional"

    result = await submit(hass, result, {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "EV OptiCharge"
    assert result["data"] == {}
    assert result["options"] == OPTIONS
    assert result["result"].unique_id == LIMIT
    await hass.async_block_till_done()
    assert result["result"].state is ConfigEntryState.LOADED


async def test_user_flow_keeps_optional_fields(hass):
    optional = {
        CONF_VOLTAGE_SENSORS: ["sensor.phase_1_voltage"],
        CONF_POWER_SENSOR: "sensor.charger_power",
        CONF_STATUS_SENSOR: "sensor.charger_status",
        CONF_CONNECTED_STATES: ["connected", "charging"],
        CONF_CHARGING_STATES: ["charging"],
        CONF_PAUSE_SWITCH: "switch.charger_pause",
    }
    result = await start(hass, REQUIRED)
    result = await submit(hass, result, RANGE)
    result = await submit(hass, result, optional)

    assert result["options"] == {**OPTIONS, **optional}


@pytest.mark.parametrize("limit_state", [None, {}])
async def test_range_suggestion_without_entity_range(hass, limit_state):
    if limit_state is None:
        hass.states.async_remove(LIMIT)
    else:
        hass.states.async_set(LIMIT, "unavailable", limit_state)

    result = await start(hass, REQUIRED)

    assert suggested(result) == {CONF_CHARGER_MIN: 6, CONF_CHARGER_MAX: 16}


@pytest.mark.parametrize(
    ("field", "count", "error"),
    [
        (CONF_CURRENT_SENSORS, 0, "no_current_sensor"),
        (CONF_CURRENT_SENSORS, 4, "too_many_sensors"),
    ],
)
async def test_current_sensor_count(hass, field, count, error):
    sensors = [f"sensor.phase_{n}_current" for n in range(count)]

    result = await start(hass, {**REQUIRED, field: sensors})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {field: error}


async def test_min_above_max(hass):
    result = await start(hass, REQUIRED)

    result = await submit(hass, result, {CONF_CHARGER_MIN: 17, CONF_CHARGER_MAX: 16})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "charger"
    assert result["errors"] == {"base": "min_above_max"}
    assert suggested(result) == {CONF_CHARGER_MIN: 17, CONF_CHARGER_MAX: 16}


@pytest.mark.parametrize(
    ("user_input", "errors"),
    [
        (
            {CONF_VOLTAGE_SENSORS: [f"sensor.phase_{n}_voltage" for n in range(4)]},
            {CONF_VOLTAGE_SENSORS: "too_many_sensors"},
        ),
        (
            {CONF_STATUS_SENSOR: "sensor.charger_status"},
            {
                CONF_CONNECTED_STATES: "states_required",
                CONF_CHARGING_STATES: "states_required",
            },
        ),
        (
            {
                CONF_CAR_STATE_SENSOR: "sensor.car_state",
                CONF_CAR_CHARGING_STATES: [" "],
            },
            {CONF_CAR_CHARGING_STATES: "states_required"},
        ),
    ],
)
async def test_invalid_optional_fields(hass, user_input, errors):
    result = await start(hass, REQUIRED)
    result = await submit(hass, result, RANGE)

    result = await submit(hass, result, user_input)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "optional"
    assert result["errors"] == errors


async def test_same_limit_entity_twice(hass):
    await add_entry(hass)

    result = await start(hass, REQUIRED)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_options_change_reloads(hass):
    entry = await add_entry(hass)

    with patch.object(
        hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload
    ) as reload:
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["step_id"] == "init"
        assert suggested(result)[CONF_LIMIT_ENTITY] == LIMIT
        result = await submit_options(hass, result, {**REQUIRED, CONF_PHASE_LIMIT: 15})
        assert suggested(result) == RANGE  # the saved range, not the entity's
        result = await submit_options(hass, result, RANGE)
        result = await submit_options(hass, result, {})
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {**OPTIONS, CONF_PHASE_LIMIT: 15}
    reload.assert_called_once_with(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED


async def test_options_can_clear_optional_field(hass):
    entry = await add_entry(
        hass, {**OPTIONS, CONF_PAUSE_SWITCH: "switch.charger_pause"}
    )

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await submit_options(hass, result, {**REQUIRED, CONF_PHASE_LIMIT: 16})
    result = await submit_options(hass, result, RANGE)
    assert suggested(result) == {CONF_PAUSE_SWITCH: "switch.charger_pause"}
    await submit_options(hass, result, {})

    assert entry.options == OPTIONS


async def test_options_new_limit_entity(hass):
    entry = await add_entry(hass)
    hass.states.async_set(OTHER_LIMIT, "10", {"min": 10, "max": 20})

    with patch.object(
        hass.config_entries, "async_reload", wraps=hass.config_entries.async_reload
    ) as reload:
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await submit_options(
            hass,
            result,
            {**REQUIRED, CONF_LIMIT_ENTITY: OTHER_LIMIT, CONF_PHASE_LIMIT: 16},
        )
        assert suggested(result) == {CONF_CHARGER_MIN: 10, CONF_CHARGER_MAX: 20}
        result = await submit_options(hass, result, RANGE)
        await submit_options(hass, result, {})
        await hass.async_block_till_done()

    assert entry.unique_id == OTHER_LIMIT
    assert entry.options[CONF_LIMIT_ENTITY] == OTHER_LIMIT
    reload.assert_called_once_with(entry.entry_id)


async def test_options_limit_entity_of_another_entry(hass):
    entry = await add_entry(hass)
    await add_entry(hass, {**OPTIONS, CONF_LIMIT_ENTITY: OTHER_LIMIT})

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await submit_options(
        hass,
        result,
        {**REQUIRED, CONF_LIMIT_ENTITY: OTHER_LIMIT, CONF_PHASE_LIMIT: 16},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_LIMIT_ENTITY: "already_configured"}


async def test_range_suggestion_outside_form_bounds(hass):
    hass.states.async_set(LIMIT, "16", {"min": 0, "max": 100})

    result = await start(hass, REQUIRED)

    assert suggested(result) == {CONF_CHARGER_MIN: 6, CONF_CHARGER_MAX: 16}
