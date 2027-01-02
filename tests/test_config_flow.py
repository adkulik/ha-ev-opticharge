"""Tests of the setup and options flow."""

from unittest.mock import patch

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.selector import SelectSelector
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.ev_opticharge.const import (
    CONF_CAR_CHARGING_STATES,
    CONF_CAR_STATE_SENSOR,
    CONF_CHARGER_MAX,
    CONF_CHARGER_MIN,
    CONF_CHARGING_STATES,
    CONF_CONNECTED_STATES,
    CONF_CURRENT_SENSORS,
    CONF_GRID_EXPORT_SENSOR,
    CONF_GRID_INVERTED,
    CONF_GRID_POWER_SENSOR,
    CONF_LIMIT_ENTITY,
    CONF_MIN_PAUSE,
    CONF_OFFLINE_STATES,
    CONF_PAUSE_SWITCH,
    CONF_PHASE_LIMIT,
    CONF_POWER_SENSOR,
    CONF_STATUS_SENSOR,
    CONF_SURPLUS_PHASES,
    CONF_VOLTAGE_SENSORS,
    DOMAIN,
)

CURRENTS = ["sensor.phase_1_current", "sensor.phase_2_current"]
LIMIT = "number.charger_limit"
OTHER_LIMIT = "number.other_charger_limit"
REQUIRED = {CONF_CURRENT_SENSORS: CURRENTS, CONF_LIMIT_ENTITY: LIMIT}
RANGE = {CONF_CHARGER_MIN: 6, CONF_CHARGER_MAX: 16}
OPTIONS = {**REQUIRED, CONF_PHASE_LIMIT: 16, **RANGE}
STATUS = "sensor.charger_status"
CAR_STATE = "sensor.car_state"
CHARGER_STATES = {
    CONF_CONNECTED_STATES: ["connected", "charging"],
    CONF_CHARGING_STATES: ["charging"],
}
CAR_STATES = {CONF_CAR_CHARGING_STATES: ["charging"]}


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
        CONF_STATUS_SENSOR: STATUS,
        CONF_PAUSE_SWITCH: "switch.charger_pause",
    }
    result = await start(hass, REQUIRED)
    result = await submit(hass, result, RANGE)
    result = await submit(hass, result, optional)
    assert result["step_id"] == "surplus"
    result = await submit(hass, result, {})
    assert result["step_id"] == "charger_states"
    result = await submit(hass, result, CHARGER_STATES)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {
        **OPTIONS,
        **optional,
        CONF_MIN_PAUSE: 10,
        **CHARGER_STATES,
    }


POWER_AND_PAUSE = {
    CONF_POWER_SENSOR: "sensor.charger_power",
    CONF_PAUSE_SWITCH: "switch.charger_pause",
}
GRID = "sensor.grid_power"
EXPORT = "sensor.grid_export"


@pytest.mark.parametrize("missing", [CONF_POWER_SENSOR, CONF_PAUSE_SWITCH])
async def test_surplus_step_needs_a_power_sensor_and_a_pause_switch(hass, missing):
    result = await to_optional(hass)
    optional = {key: v for key, v in POWER_AND_PAUSE.items() if key != missing}
    result = await submit(hass, result, optional)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert (CONF_MIN_PAUSE in result["options"]) is (missing == CONF_POWER_SENSOR)


async def test_surplus_step_stores_whole_numbers_and_what_is_set(hass):
    result = await to_optional(hass)
    result = await submit(hass, result, {**POWER_AND_PAUSE, CONF_MIN_PAUSE: 25.0})
    assert suggested(result) == {CONF_SURPLUS_PHASES: 2}
    result = await submit(
        hass,
        result,
        {
            CONF_GRID_POWER_SENSOR: GRID,
            CONF_GRID_INVERTED: True,
            CONF_SURPLUS_PHASES: 1.0,
        },
    )
    options = result["options"]
    assert options[CONF_GRID_POWER_SENSOR] == GRID
    assert options[CONF_GRID_INVERTED] is True
    assert CONF_GRID_EXPORT_SENSOR not in options
    for key, value in ((CONF_SURPLUS_PHASES, 1), (CONF_MIN_PAUSE, 25)):
        assert options[key] == value
        assert type(options[key]) is int


@pytest.mark.parametrize(
    ("user_input", "errors"),
    [
        (
            {CONF_GRID_EXPORT_SENSOR: EXPORT},
            {CONF_GRID_POWER_SENSOR: "grid_power_missing"},
        ),
        (
            {CONF_GRID_POWER_SENSOR: GRID, CONF_GRID_EXPORT_SENSOR: GRID},
            {CONF_GRID_EXPORT_SENSOR: "same_sensor"},
        ),
        (
            {
                CONF_GRID_POWER_SENSOR: GRID,
                CONF_GRID_EXPORT_SENSOR: EXPORT,
                CONF_GRID_INVERTED: True,
            },
            {CONF_GRID_INVERTED: "inverted_with_export"},
        ),
    ],
)
async def test_surplus_step_refuses_what_does_not_fit(hass, user_input, errors):
    result = await to_optional(hass)
    result = await submit(hass, result, POWER_AND_PAUSE)
    result = await submit(hass, result, user_input)
    assert result["step_id"] == "surplus"
    assert result["errors"] == errors
    result = await submit(hass, result, {CONF_GRID_POWER_SENSOR: GRID})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_options_suggest_and_can_clear_the_surplus_sensors(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=LIMIT,
        options={
            **OPTIONS,
            **POWER_AND_PAUSE,
            CONF_MIN_PAUSE: 30,
            CONF_GRID_POWER_SENSOR: GRID,
            CONF_GRID_EXPORT_SENSOR: EXPORT,
            CONF_SURPLUS_PHASES: 1,
        },
    )
    entry.add_to_hass(hass)
    result = await options_to_optional(hass, entry)
    assert suggested(result)[CONF_MIN_PAUSE] == 30
    result = await submit_options(hass, result, {**POWER_AND_PAUSE, CONF_MIN_PAUSE: 30})
    assert suggested(result)[CONF_GRID_POWER_SENSOR] == GRID
    assert suggested(result)[CONF_GRID_EXPORT_SENSOR] == EXPORT
    assert suggested(result)[CONF_SURPLUS_PHASES] == 1
    result = await submit_options(hass, result, {CONF_SURPLUS_PHASES: 1})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {**OPTIONS, **POWER_AND_PAUSE, CONF_MIN_PAUSE: 30}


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


# Choosing the states


def offered(result, field):
    """Return the states a field of a form offers."""
    selector = result["data_schema"].schema[field]
    assert isinstance(selector, SelectSelector)
    assert selector.config["multiple"] is True
    assert selector.config["custom_value"] is True
    return list(selector.config["options"])


async def to_optional(hass):
    """Go through the first two steps of the user flow."""
    result = await start(hass, REQUIRED)
    return await submit(hass, result, RANGE)


async def options_to_optional(hass, entry):
    """Go through the first two steps of the options flow."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await submit_options(hass, result, {**REQUIRED, CONF_PHASE_LIMIT: 16})
    return await submit_options(hass, result, RANGE)


async def test_the_states_of_the_status_sensor_are_offered(hass):
    hass.states.async_set(
        STATUS, "paused", {"options": ["ready", "charging", "paused"]}
    )
    result = await to_optional(hass)

    result = await submit(hass, result, {CONF_STATUS_SENSOR: STATUS})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "charger_states"
    for field in (CONF_CONNECTED_STATES, CONF_CHARGING_STATES):
        assert offered(result, field) == ["ready", "charging", "paused"]
    placeholders = result["description_placeholders"]
    assert placeholders["current"] == "paused"
    assert placeholders["sensor"] == STATUS
    assert placeholders["history_note"] != ""  # no recorder in this test


async def test_a_sensor_without_a_state_says_so(hass):
    result = await to_optional(hass)
    result = await submit(hass, result, {CONF_STATUS_SENSOR: STATUS})

    assert result["step_id"] == "charger_states"
    assert offered(result, CONF_CONNECTED_STATES) == []
    assert result["description_placeholders"]["current"] not in ("", "None", "unknown")


async def test_a_state_can_be_typed(hass):
    hass.states.async_set(STATUS, "ready")
    result = await to_optional(hass)
    result = await submit(hass, result, {CONF_STATUS_SENSOR: STATUS})

    typed = {
        CONF_CONNECTED_STATES: ["never seen yet ", "charging"],
        CONF_CHARGING_STATES: ["charging"],
    }
    result = await submit(hass, result, typed)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"][CONF_CONNECTED_STATES] == ["never seen yet", "charging"]


@pytest.mark.parametrize(
    ("chosen", "errors"),
    [
        (
            {CONF_CONNECTED_STATES: [], CONF_CHARGING_STATES: ["charging"]},
            {CONF_CONNECTED_STATES: "states_required"},
        ),
        (
            {CONF_CONNECTED_STATES: ["connected"], CONF_CHARGING_STATES: [" "]},
            {CONF_CHARGING_STATES: "states_required"},
        ),
        (
            {},
            {
                CONF_CONNECTED_STATES: "states_required",
                CONF_CHARGING_STATES: "states_required",
            },
        ),
    ],
)
async def test_both_charger_lists_are_required(hass, chosen, errors):
    result = await to_optional(hass)
    result = await submit(hass, result, {CONF_STATUS_SENSOR: STATUS})

    result = await submit(hass, result, chosen)

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "charger_states"
    assert result["errors"] == errors


async def test_without_text_sensors_there_are_no_state_steps(hass):
    result = await to_optional(hass)
    result = await submit(hass, result, {CONF_PAUSE_SWITCH: "switch.charger_pause"})

    assert result["type"] is FlowResultType.CREATE_ENTRY
    for key in (CONF_CONNECTED_STATES, CONF_CHARGING_STATES, CONF_CAR_CHARGING_STATES):
        assert key not in result["options"]


async def test_the_car_sensor_has_its_own_step(hass):
    hass.states.async_set(CAR_STATE, "idle", {"options": ["idle", "charging"]})
    result = await to_optional(hass)
    result = await submit(hass, result, {CONF_CAR_STATE_SENSOR: CAR_STATE})

    assert result["step_id"] == "car_states"
    assert offered(result, CONF_CAR_CHARGING_STATES) == ["idle", "charging"]
    assert result["description_placeholders"]["current"] == "idle"

    result = await submit(hass, result, {CONF_CAR_CHARGING_STATES: []})
    assert result["errors"] == {CONF_CAR_CHARGING_STATES: "states_required"}

    result = await submit(hass, result, CAR_STATES)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {
        **OPTIONS,
        CONF_CAR_STATE_SENSOR: CAR_STATE,
        **CAR_STATES,
    }


async def test_both_sensors_give_both_steps(hass):
    result = await to_optional(hass)
    result = await submit(
        hass, result, {CONF_STATUS_SENSOR: STATUS, CONF_CAR_STATE_SENSOR: CAR_STATE}
    )
    assert result["step_id"] == "charger_states"
    result = await submit(hass, result, CHARGER_STATES)
    assert result["step_id"] == "car_states"
    result = await submit(hass, result, CAR_STATES)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"] == {
        **OPTIONS,
        CONF_STATUS_SENSOR: STATUS,
        CONF_CAR_STATE_SENSOR: CAR_STATE,
        **CHARGER_STATES,
        **CAR_STATES,
    }


FULL = {
    **OPTIONS,
    CONF_STATUS_SENSOR: STATUS,
    CONF_CAR_STATE_SENSOR: CAR_STATE,
    **CHARGER_STATES,
    **CAR_STATES,
}


async def test_saving_the_options_untouched_changes_nothing(hass):
    hass.states.async_set(STATUS, "ready")
    entry = await add_entry(hass, FULL)

    result = await options_to_optional(hass, entry)
    result = await submit_options(hass, result, suggested(result))
    assert result["step_id"] == "charger_states"
    assert suggested(result) == CHARGER_STATES
    # What was saved stays on offer, though the sensor never showed it here.
    assert offered(result, CONF_CONNECTED_STATES) == ["ready", "connected", "charging"]
    result = await submit_options(hass, result, suggested(result))
    assert result["step_id"] == "car_states"
    assert suggested(result) == CAR_STATES
    result = await submit_options(hass, result, suggested(result))

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == FULL


async def test_removing_the_status_sensor_drops_its_lists(hass):
    entry = await add_entry(hass, FULL)

    result = await options_to_optional(hass, entry)
    result = await submit_options(hass, result, {CONF_CAR_STATE_SENSOR: CAR_STATE})
    assert result["step_id"] == "car_states"
    await submit_options(hass, result, CAR_STATES)

    assert entry.options == {**OPTIONS, CONF_CAR_STATE_SENSOR: CAR_STATE, **CAR_STATES}


async def test_another_status_sensor_starts_with_nothing_chosen(hass):
    other = "sensor.other_charger_status"
    hass.states.async_set(other, "idle")
    entry = await add_entry(hass, FULL)

    result = await options_to_optional(hass, entry)
    result = await submit_options(
        hass, result, {CONF_STATUS_SENSOR: other, CONF_CAR_STATE_SENSOR: CAR_STATE}
    )

    assert result["step_id"] == "charger_states"
    assert suggested(result) == {}
    assert offered(result, CONF_CONNECTED_STATES) == ["idle"]


@pytest.mark.with_recorder
async def test_recorded_states_are_offered_without_a_note(hass):
    for state in ("ready", "charging", "paused"):
        hass.states.async_set(STATUS, state)
    await async_wait_recording_done(hass)
    result = await to_optional(hass)

    result = await submit(hass, result, {CONF_STATUS_SENSOR: STATUS})

    assert set(offered(result, CONF_CONNECTED_STATES)) == {
        "ready",
        "charging",
        "paused",
    }
    assert result["description_placeholders"]["history_note"] == ""


async def test_offline_states_are_optional_and_saved(hass):
    hass.states.async_set(STATUS, "ready")
    result = await to_optional(hass)
    result = await submit(hass, result, {CONF_STATUS_SENSOR: STATUS})
    chosen = {
        CONF_CONNECTED_STATES: ["connected"],
        CONF_CHARGING_STATES: ["charging"],
        CONF_OFFLINE_STATES: ["Disconnected"],
    }
    result = await submit(hass, result, chosen)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["options"][CONF_OFFLINE_STATES] == ["Disconnected"]


async def test_an_offline_state_cannot_mean_connected_too(hass):
    hass.states.async_set(STATUS, "ready")
    result = await to_optional(hass)
    result = await submit(hass, result, {CONF_STATUS_SENSOR: STATUS})
    chosen = {
        CONF_CONNECTED_STATES: ["connected"],
        CONF_CHARGING_STATES: ["charging"],
        CONF_OFFLINE_STATES: ["connected"],
    }
    result = await submit(hass, result, chosen)
    assert result["errors"] == {CONF_OFFLINE_STATES: "states_overlap"}
