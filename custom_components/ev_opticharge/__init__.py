"""EV OptiCharge: keep EV charging under the connection's current limit."""

from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant

from .controller import Controller, EvOptiChargeConfigEntry
from .storage import entry_store

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]


async def async_setup_entry(
    hass: HomeAssistant, entry: EvOptiChargeConfigEntry
) -> bool:
    """Set up an entry."""
    controller = entry.runtime_data = Controller(hass, entry)
    await controller.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def async_stop(_event: Event) -> None:
        """Stop with Home Assistant, which does not unload its entries."""
        await controller.async_stop()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, async_stop)
    )
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: EvOptiChargeConfigEntry
) -> bool:
    """Unload an entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        await entry.runtime_data.async_stop()
    return unloaded


async def async_remove_entry(
    hass: HomeAssistant, entry: EvOptiChargeConfigEntry
) -> None:
    """Remove what is stored for an entry."""
    await entry_store(hass, entry.entry_id).async_remove()


async def _async_reload(hass: HomeAssistant, entry: EvOptiChargeConfigEntry) -> None:
    """Reload an entry after its options changed."""
    await hass.config_entries.async_reload(entry.entry_id)
