"""Times of EV OptiCharge."""

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .controller import EvOptiChargeConfigEntry
from .entity import EvOptiChargeEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EvOptiChargeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the boundaries of the time window."""
    async_add_entities(
        WindowBoundary(entry, key) for key in ("window_start", "window_end")
    )


class WindowBoundary(EvOptiChargeEntity, TimeEntity):
    """The start or end of the time window; its key names the controller's value."""

    def __init__(self, entry: EvOptiChargeConfigEntry, key: str) -> None:
        """Set up the boundary."""
        super().__init__(entry, key)
        self._value_name = key

    @property
    def native_value(self) -> time:
        """Return the local time of the boundary."""
        return getattr(self._controller, self._value_name)

    async def async_set_value(self, value: time) -> None:
        """Change the boundary."""
        await self._controller.async_set(**{self._value_name: value})
