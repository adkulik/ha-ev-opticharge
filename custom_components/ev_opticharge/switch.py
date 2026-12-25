"""Switches of EV OptiCharge."""

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .controller import EvOptiChargeConfigEntry
from .entity import EvOptiChargeEntity
from .readings import has_surplus

# The value of the controller behind each switch.
SWITCHES = {
    "dynamic_limit": "enabled",
    "charge_to_target": "to_target",
    "use_window": "use_window",
}
# Only with the sensors that surplus charging needs.
SURPLUS_SWITCHES = {"surplus_charging": "surplus"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EvOptiChargeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switches."""
    switches = dict(SWITCHES)
    if has_surplus(entry.options):
        switches |= SURPLUS_SWITCHES
    async_add_entities(
        ControllerSwitch(entry, key, name) for key, name in switches.items()
    )


class ControllerSwitch(EvOptiChargeEntity, SwitchEntity):
    """Switches a value of the controller."""

    def __init__(self, entry: EvOptiChargeConfigEntry, key: str, name: str) -> None:
        """Set up the switch for a value of the controller."""
        super().__init__(entry, key)
        self._value_name = name

    @property
    def is_on(self) -> bool:
        """Return whether the value is on."""
        return getattr(self._controller, self._value_name)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch the value on."""
        await self._controller.async_set(**{self._value_name: True})

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the value off."""
        await self._controller.async_set(**{self._value_name: False})
