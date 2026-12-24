"""Base of the entities."""

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .controller import EvOptiChargeConfigEntry


class EvOptiChargeEntity(Entity):
    """Shows or sets a value of the controller."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: EvOptiChargeConfigEntry, key: str) -> None:
        """Set up the entity for a key."""
        self._controller = entry.runtime_data
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Follow the controller."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, self._controller.signal, self._handle_update
            )
        )

    @callback
    def _handle_update(self) -> None:
        """Write the state after the controller took a decision."""
        self.async_write_ha_state()
