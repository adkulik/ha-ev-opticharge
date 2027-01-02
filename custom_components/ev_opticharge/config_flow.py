"""Setup and options flow of EV OptiCharge."""

from collections.abc import Mapping
from math import ceil, floor
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)
from homeassistant.helpers.translation import async_get_translations

from .const import (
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
    CONF_SOC_ESTIMATE_SENSOR,
    CONF_SOC_SENSOR,
    CONF_STATUS_SENSOR,
    CONF_SURPLUS_PHASES,
    CONF_VOLTAGE_SENSORS,
    DEFAULT_CHARGER_MAX,
    DEFAULT_CHARGER_MIN,
    DEFAULT_MIN_PAUSE,
    DEFAULT_PHASE_LIMIT,
    DOMAIN,
    HIGHEST_MIN_PAUSE,
    LOWEST_MIN_PAUSE,
    MAX_PHASES,
    TITLE,
)
from .states import async_known_states


def _entity(domain: str | list[str], multiple: bool = False) -> EntitySelector:
    """Return a selector for entities of a domain."""
    return EntitySelector(EntitySelectorConfig(domain=domain, multiple=multiple))


def _amps(maximum: int) -> NumberSelector:
    """Return a selector for a current in whole amps."""
    return NumberSelector(
        NumberSelectorConfig(
            min=1,
            max=maximum,
            step=1,
            unit_of_measurement="A",
            mode=NumberSelectorMode.BOX,
        )
    )


MAX_CHARGER_AMPS = 80
CHARGER_AMPS = _amps(MAX_CHARGER_AMPS)

REQUIRED_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CURRENT_SENSORS): _entity("sensor", multiple=True),
        vol.Required(CONF_LIMIT_ENTITY): _entity("number"),
        vol.Required(CONF_PHASE_LIMIT, default=DEFAULT_PHASE_LIMIT): _amps(200),
    }
)
CHARGER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_CHARGER_MIN): CHARGER_AMPS,
        vol.Required(CONF_CHARGER_MAX): CHARGER_AMPS,
    }
)
OPTIONAL_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_VOLTAGE_SENSORS): _entity("sensor", multiple=True),
        vol.Optional(CONF_POWER_SENSOR): _entity("sensor"),
        vol.Optional(CONF_STATUS_SENSOR): _entity(["sensor", "binary_sensor"]),
        vol.Optional(CONF_PAUSE_SWITCH): _entity("switch"),
        vol.Optional(CONF_MIN_PAUSE, default=DEFAULT_MIN_PAUSE): NumberSelector(
            NumberSelectorConfig(
                min=LOWEST_MIN_PAUSE,
                max=HIGHEST_MIN_PAUSE,
                step=1,
                unit_of_measurement="min",
                mode=NumberSelectorMode.BOX,
            )
        ),
        vol.Optional(CONF_SOC_SENSOR): _entity("sensor"),
        vol.Optional(CONF_SOC_ESTIMATE_SENSOR): _entity("sensor"),
        vol.Optional(CONF_CAR_STATE_SENSOR): _entity(["sensor", "binary_sensor"]),
    }
)
SURPLUS_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_GRID_POWER_SENSOR): _entity("sensor"),
        vol.Optional(CONF_GRID_EXPORT_SENSOR): _entity("sensor"),
        vol.Optional(CONF_GRID_INVERTED, default=False): BooleanSelector(),
        vol.Optional(CONF_SURPLUS_PHASES): NumberSelector(
            NumberSelectorConfig(
                min=1, max=MAX_PHASES, step=1, mode=NumberSelectorMode.BOX
            )
        ),
    }
)
# A sensor with a text state is of no use without the states that matter.
STATES_OF_SENSOR = {
    CONF_STATUS_SENSOR: (
        CONF_CONNECTED_STATES,
        CONF_CHARGING_STATES,
        CONF_OFFLINE_STATES,
    ),
    CONF_CAR_STATE_SENSOR: (CONF_CAR_CHARGING_STATES,),
}
# Most chargers need none: not being available counts without being listed.
OPTIONAL_STATES = {CONF_OFFLINE_STATES}
# Shown where a sensor has no state or no history, if no translation is found.
NO_STATE = "\u2014"
NO_HISTORY = "No history was available for this sensor."


def _range_of(hass: HomeAssistant, entity_id: str) -> dict[str, int]:
    """Return the charger range to suggest for a limit entity."""
    state = hass.states.get(entity_id)
    attributes = {} if state is None else state.attributes
    minimum = ceil(attributes.get("min", DEFAULT_CHARGER_MIN))
    maximum = floor(attributes.get("max", DEFAULT_CHARGER_MAX))
    # Some number entities allow values that are no charging current, such as 0.
    if not 1 <= minimum <= MAX_CHARGER_AMPS:
        minimum = DEFAULT_CHARGER_MIN
    if not 1 <= maximum <= MAX_CHARGER_AMPS:
        maximum = DEFAULT_CHARGER_MAX
    return {CONF_CHARGER_MIN: minimum, CONF_CHARGER_MAX: maximum}


def _required_errors(user_input: Mapping[str, Any]) -> dict[str, str]:
    """Check the step with the required entities."""
    count = len(user_input[CONF_CURRENT_SENSORS])
    if count == 0:
        return {CONF_CURRENT_SENSORS: "no_current_sensor"}
    if count > MAX_PHASES:
        return {CONF_CURRENT_SENSORS: "too_many_sensors"}
    return {}


def _optional_values(user_input: Mapping[str, Any]) -> dict[str, Any]:
    """Return the optional fields that hold a value."""
    values = {key: value for key, value in user_input.items() if value}
    # Without a way to pause its length means nothing.
    if CONF_MIN_PAUSE in values:
        if CONF_PAUSE_SWITCH in values:
            values[CONF_MIN_PAUSE] = int(values[CONF_MIN_PAUSE])
        else:
            del values[CONF_MIN_PAUSE]
    return values


def _surplus_errors(values: Mapping[str, Any]) -> dict[str, str]:
    """Check the step with the grid's power."""
    if CONF_GRID_EXPORT_SENSOR not in values:
        return {}
    if CONF_GRID_POWER_SENSOR not in values:
        return {CONF_GRID_POWER_SENSOR: "grid_power_missing"}
    if values[CONF_GRID_EXPORT_SENSOR] == values[CONF_GRID_POWER_SENSOR]:
        return {CONF_GRID_EXPORT_SENSOR: "same_sensor"}
    if CONF_GRID_INVERTED in values:
        return {CONF_GRID_INVERTED: "inverted_with_export"}
    return {}


def _optional_errors(values: Mapping[str, Any]) -> dict[str, str]:
    """Check the step with the optional fields."""
    if len(values.get(CONF_VOLTAGE_SENSORS, [])) > MAX_PHASES:
        return {CONF_VOLTAGE_SENSORS: "too_many_sensors"}
    return {}


def _chosen_states(user_input: Mapping[str, Any], fields: tuple[str, ...]) -> dict:
    """Return the states chosen for each field, tidied and without repeats."""
    return {
        field: list(
            dict.fromkeys(
                text for text in (s.strip() for s in user_input.get(field, [])) if text
            )
        )
        for field in fields
    }


def _states_schema(fields: tuple[str, ...], states: list[str]) -> vol.Schema:
    """Return a form to choose states from, where others can be typed too."""
    selector = SelectSelector(
        SelectSelectorConfig(
            options=states,
            multiple=True,
            custom_value=True,
            mode=SelectSelectorMode.DROPDOWN,
        )
    )
    # Optional, so that an empty choice is answered with this flow's own error.
    return vol.Schema({vol.Optional(field): selector for field in fields})


class _SettingsSteps:
    """The steps that setup and options share; each builds on the one before."""

    # Saved options, suggested again when they are changed.
    _saved: Mapping[str, Any] = {}
    _options: dict[str, Any]

    def _form(
        self,
        step_id: str,
        schema: vol.Schema,
        suggested: Mapping[str, Any],
        errors: dict[str, str],
    ) -> ConfigFlowResult:
        """Show a step."""
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )

    async def _async_check_limit_entity(self, entity_id: str) -> dict[str, str]:
        """Check that no other entry uses the limit entity."""
        raise NotImplementedError

    async def _async_required_step(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Ask for the required entities and the phase limit."""
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _required_errors(user_input)
            if not errors:
                errors = await self._async_check_limit_entity(
                    user_input[CONF_LIMIT_ENTITY]
                )
            if not errors:
                self._options = {
                    **user_input,
                    CONF_PHASE_LIMIT: int(user_input[CONF_PHASE_LIMIT]),
                }
                return await self.async_step_charger()
        return self._form(step_id, REQUIRED_SCHEMA, user_input or self._saved, errors)

    async def async_step_charger(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the charger's current range."""
        errors: dict[str, str] = {}
        if user_input is not None:
            values = {key: int(value) for key, value in user_input.items()}
            if values[CONF_CHARGER_MIN] <= values[CONF_CHARGER_MAX]:
                self._options.update(values)
                return await self.async_step_optional()
            errors["base"] = "min_above_max"

        entity_id = self._options[CONF_LIMIT_ENTITY]
        if user_input is not None:
            suggested = user_input
        elif entity_id == self._saved.get(CONF_LIMIT_ENTITY):
            suggested = self._saved
        else:
            suggested = _range_of(self.hass, entity_id)
        return self._form("charger", CHARGER_SCHEMA, suggested, errors)

    async def async_step_optional(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the optional entities."""
        errors: dict[str, str] = {}
        if user_input is not None:
            values = _optional_values(user_input)
            errors = _optional_errors(values)
            if not errors:
                self._options.update(values)
                if CONF_POWER_SENSOR in values and CONF_PAUSE_SWITCH in values:
                    return await self.async_step_surplus()
                return await self._async_next_states_step(None)
        suggested = self._saved if user_input is None else user_input
        return self._form("optional", OPTIONAL_SCHEMA, suggested, errors)

    async def async_step_surplus(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the grid's power, which surplus charging follows."""
        errors: dict[str, str] = {}
        phases = len(self._options[CONF_CURRENT_SENSORS])
        if user_input is not None:
            values = {key: value for key, value in user_input.items() if value}
            errors = _surplus_errors(values)
            if not errors:
                if CONF_GRID_POWER_SENSOR in values:
                    values[CONF_SURPLUS_PHASES] = int(
                        values.get(CONF_SURPLUS_PHASES, phases)
                    )
                    self._options.update(values)
                return await self._async_next_states_step(None)
        suggested = (
            {CONF_SURPLUS_PHASES: phases, **self._saved}
            if user_input is None
            else user_input
        )
        return self._form("surplus", SURPLUS_SCHEMA, suggested, errors)

    async def _async_next_states_step(self, after: str | None) -> ConfigFlowResult:
        """Go to the next sensor whose states have to be chosen, or save."""
        sensors = list(STATES_OF_SENSOR)
        for sensor in sensors[sensors.index(after) + 1 if after else 0 :]:
            if sensor in self._options:
                if sensor == CONF_STATUS_SENSOR:
                    return await self.async_step_charger_states()
                return await self.async_step_car_states()
        return self._async_save(self._options)

    async def _async_states_step(
        self, step_id: str, sensor: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Ask which states of a sensor mean what."""
        fields = STATES_OF_SENSOR[sensor]
        errors: dict[str, str] = {}
        if user_input is not None:
            chosen = _chosen_states(user_input, fields)
            errors = {
                field: "states_required"
                for field, states in chosen.items()
                if not states and field not in OPTIONAL_STATES
            }
            offline = set(chosen.get(CONF_OFFLINE_STATES, ()))
            if any(
                offline & set(states)
                for field, states in chosen.items()
                if field != CONF_OFFLINE_STATES
            ):
                errors[CONF_OFFLINE_STATES] = "states_overlap"
            if not errors:
                for field, states in chosen.items():
                    if states:
                        self._options[field] = states
                    else:
                        self._options.pop(field, None)
                return await self._async_next_states_step(sensor)

        entity_id = self._options[sensor]
        # What was chosen for another sensor says nothing about this one.
        saved = self._saved if self._saved.get(sensor) == entity_id else {}
        kept = [state for field in fields for state in saved.get(field, [])]
        known = await async_known_states(self.hass, entity_id, kept)
        texts = await async_get_translations(
            self.hass, self.hass.config.language, "exceptions", {DOMAIN}
        )

        def text(key: str, default: str) -> str:
            return texts.get(f"component.{DOMAIN}.exceptions.{key}.message", default)

        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(
                _states_schema(fields, known.states),
                saved if user_input is None else user_input,
            ),
            errors=errors,
            description_placeholders={
                "sensor": entity_id,
                "current": known.current or text("no_state_now", NO_STATE),
                "history_note": (
                    "" if known.history_read else text("no_history", NO_HISTORY)
                ),
            },
        )

    async def async_step_charger_states(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which states of the charger mean connected and charging."""
        return await self._async_states_step(
            "charger_states", CONF_STATUS_SENSOR, user_input
        )

    async def async_step_car_states(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which states of the car mean charging."""
        return await self._async_states_step(
            "car_states", CONF_CAR_STATE_SENSOR, user_input
        )

    def _async_save(self, options: dict[str, Any]) -> ConfigFlowResult:
        """Store the settings and end the flow."""
        raise NotImplementedError


class EvOptiChargeConfigFlow(_SettingsSteps, ConfigFlow, domain=DOMAIN):
    """Set up an entry, one per charger limit entity."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return EvOptiChargeOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start the setup."""
        return await self._async_required_step("user", user_input)

    async def _async_check_limit_entity(self, entity_id: str) -> dict[str, str]:
        """Abort if the limit entity is set up already."""
        await self.async_set_unique_id(entity_id)
        self._abort_if_unique_id_configured()
        return {}

    def _async_save(self, options: dict[str, Any]) -> ConfigFlowResult:
        """Create the entry; all settings are options."""
        return self.async_create_entry(title=TITLE, data={}, options=options)


class EvOptiChargeOptionsFlow(_SettingsSteps, OptionsFlow):
    """Change the settings of an entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Start changing the settings."""
        self._saved = self.config_entry.options
        return await self._async_required_step("init", user_input)

    async def _async_check_limit_entity(self, entity_id: str) -> dict[str, str]:
        """Refuse the limit entity of another entry."""
        other = self.hass.config_entries.async_entry_for_domain_unique_id(
            DOMAIN, entity_id
        )
        if other is not None and other.entry_id != self.config_entry.entry_id:
            return {CONF_LIMIT_ENTITY: "already_configured"}
        return {}

    def _async_save(self, options: dict[str, Any]) -> ConfigFlowResult:
        """Save the options and keep the unique ID on the limit entity."""
        # Saving is also the way to say that a learned state was learned wrongly.
        controller = getattr(self.config_entry, "runtime_data", None)
        if controller is not None:
            controller.forget_learned()
        # In one update, so that the entry reloads only once.
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            unique_id=options[CONF_LIMIT_ENTITY],
            options=options,
        )
        return self.async_create_entry(data=options)
