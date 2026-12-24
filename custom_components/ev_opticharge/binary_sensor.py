"""Binary sensor of EV OptiCharge."""

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .controller import EvOptiChargeConfigEntry
from .entity import EvOptiChargeEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EvOptiChargeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the overload sensor."""
    async_add_entities([Overload(entry, "overload")])


class Overload(EvOptiChargeEntity, BinarySensorEntity):
    """Whether a phase is above the limit."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self) -> bool:
        """Return whether there is an overload."""
        return self._controller.decision.overload
