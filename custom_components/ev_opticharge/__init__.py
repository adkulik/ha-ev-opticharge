"""EV OptiCharge: keep EV charging under the connection's current limit."""

import logging

from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    EVENT_HOMEASSISTANT_STOP,
    SERVICE_TURN_ON,
    Platform,
)
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from .card import async_register_card
from .const import DOMAIN
from .controller import Controller, EvOptiChargeConfigEntry
from .readings import has_surplus
from .storage import async_load_stored, entry_store, switch_with_pause

_LOGGER = logging.getLogger(__name__)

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
    try:
        await async_register_card(hass)
    except Exception as err:  # noqa: BLE001 - the card is optional, charging is not
        _LOGGER.warning("The dashboard card could not be set up: %r", err)
    controller = entry.runtime_data = Controller(hass, entry)
    await controller.async_start()
    if not has_surplus(entry.options):
        _remove_surplus_entities(hass, entry)
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        await controller.async_stop()
        raise

    async def async_stop(_event: Event) -> None:
        """Stop with Home Assistant, which does not unload its entries."""
        await controller.async_stop()

    entry.async_on_unload(
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, async_stop)
    )
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


def _remove_surplus_entities(
    hass: HomeAssistant, entry: EvOptiChargeConfigEntry
) -> None:
    """Remove the controls of surplus charging that are left from earlier."""
    registry = er.async_get(hass)
    for platform, key in (
        (Platform.SWITCH, "surplus_charging"),
        (Platform.NUMBER, "grid_assist"),
    ):
        entity_id = registry.async_get_entity_id(
            platform, DOMAIN, f"{entry.entry_id}_{key}"
        )
        if entity_id is not None:
            registry.async_remove(entity_id)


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
    """End a pause of this integration and remove what is stored for the entry."""
    store = entry_store(hass, entry.entry_id)
    stored = await async_load_stored(store)
    await store.async_remove()
    ir.async_delete_issue(hass, DOMAIN, f"states_incomplete_{entry.entry_id}")
    paused = switch_with_pause(stored, entry.options)
    if paused is None:
        return
    try:
        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: paused}, blocking=True
        )
    except Exception as err:  # noqa: BLE001 - any integration may be behind it
        _LOGGER.warning("Resuming charging with %s failed: %r", paused, err)


async def _async_reload(hass: HomeAssistant, entry: EvOptiChargeConfigEntry) -> None:
    """Reload an entry after its options changed."""
    await hass.config_entries.async_reload(entry.entry_id)
