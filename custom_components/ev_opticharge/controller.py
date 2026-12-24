"""Runs the control core on the state of Home Assistant."""

import logging
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.number import (
    ATTR_VALUE,
    SERVICE_SET_VALUE,
)
from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .const import (
    CONF_LIMIT_ENTITY,
    CONF_PAUSE_SWITCH,
    DEFAULT_TARGET_SOC,
    EVENT,
)
from .core import Decision, Memory, step
from .readings import SourceReader, settings_from

_LOGGER = logging.getLogger(__name__)

TICK = timedelta(seconds=10)

type EvOptiChargeConfigEntry = ConfigEntry[Controller]


class Controller:
    """Applies the core's decisions and keeps what it and the user set."""

    def __init__(self, hass: HomeAssistant, entry: EvOptiChargeConfigEntry) -> None:
        """Prepare a controller for an entry."""
        self._hass = hass
        self._entry = entry
        self._settings = settings_from(entry.options)
        self._reader = SourceReader(hass, entry.options)
        self._memory = Memory()
        self._cancel_tick: CALLBACK_TYPE | None = None
        self._logged_failures: set[tuple[str, type[Exception]]] = set()

        self.decision = Decision()
        self.enabled = True
        self.to_target = True
        self.target_soc: float = DEFAULT_TARGET_SOC

    async def async_start(self) -> None:
        """Take the first decision and start the regular ones."""
        self._update()
        self._cancel_tick = async_track_time_interval(self._hass, self._tick, TICK)

    async def async_stop(self) -> None:
        """Stop deciding."""
        if self._cancel_tick is not None:
            self._cancel_tick()
            self._cancel_tick = None

    async def async_set(self, **changes: Any) -> None:
        """Change values the user controls and act on them at once."""
        for name, value in changes.items():
            setattr(self, name, value)
        self._update()

    @callback
    def _tick(self, _now: datetime) -> None:
        """Handle the regular check."""
        self._update()

    @callback
    def _update(self) -> None:
        """Take a decision on the current states and apply it."""
        readings = self._reader.read(
            dt_util.utcnow().timestamp(),
            enabled=self.enabled,
            to_target=self.to_target,
            target_soc=self.target_soc,
        )
        self.decision, self._memory = step(self._settings, readings, self._memory)
        self._apply(self.decision)

    @callback
    def _apply(self, decision: Decision) -> None:
        """Carry out a decision."""
        if decision.set_to_target is not None:
            self.to_target = decision.set_to_target
        if decision.set_limit is not None:
            self._call(
                NUMBER_DOMAIN,
                SERVICE_SET_VALUE,
                CONF_LIMIT_ENTITY,
                {ATTR_VALUE: decision.set_limit},
            )
        if decision.pause is not None:
            service = SERVICE_TURN_OFF if decision.pause else SERVICE_TURN_ON
            self._call(SWITCH_DOMAIN, service, CONF_PAUSE_SWITCH, {})
        for event in decision.events:
            self._hass.bus.async_fire(
                EVENT, {"type": event, "entry_id": self._entry.entry_id}
            )

    @callback
    def _call(self, domain: str, service: str, key: str, data: dict[str, Any]) -> None:
        """Call a service on a configured entity without waiting for it.

        Each call has its own task, so that a slow or failing one holds up
        neither the next decision nor a pause.
        """
        data = {ATTR_ENTITY_ID: self._entry.options[key], **data}
        self._entry.async_create_task(
            self._hass, self._async_call(domain, service, data)
        )

    async def _async_call(
        self, domain: str, service: str, data: dict[str, Any]
    ) -> None:
        """Call a service; a failure is left to the core, which repeats commands."""
        name = f"{domain}.{service}"
        try:
            await self._hass.services.async_call(domain, service, data, blocking=True)
        except Exception as err:  # noqa: BLE001 - any integration may be behind it
            failure = (name, type(err))
            if failure not in self._logged_failures:
                self._logged_failures.add(failure)
                _LOGGER.warning(
                    "Calling %s for %s failed: %r", name, data[ATTR_ENTITY_ID], err
                )
        else:
            self._logged_failures = {
                failure for failure in self._logged_failures if failure[0] != name
            }
