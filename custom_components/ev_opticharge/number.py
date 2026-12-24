"""Number of EV OptiCharge."""

from homeassistant.components.number import NumberEntity
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAX_TARGET_SOC, MIN_TARGET_SOC
from .controller import EvOptiChargeConfigEntry
from .entity import EvOptiChargeEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EvOptiChargeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the charge target."""
    async_add_entities([ChargeTarget(entry, "charge_target")])


class ChargeTarget(EvOptiChargeEntity, NumberEntity):
    """The state of charge to stop at."""

    _attr_native_min_value = MIN_TARGET_SOC
    _attr_native_max_value = MAX_TARGET_SOC
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE

    @property
    def native_value(self) -> float:
        """Return the charge target."""
        return self._controller.target_soc

    async def async_set_native_value(self, value: float) -> None:
        """Change the charge target."""
        await self._controller.async_set(target_soc=value)
