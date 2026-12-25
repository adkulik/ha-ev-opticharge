"""Numbers of EV OptiCharge."""

from homeassistant.components.number import NumberDeviceClass, NumberEntity
from homeassistant.const import PERCENTAGE, UnitOfPower
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import MAX_GRID_ASSIST, MAX_TARGET_SOC, MIN_TARGET_SOC
from .controller import EvOptiChargeConfigEntry
from .entity import EvOptiChargeEntity
from .readings import has_surplus


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EvOptiChargeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the charge target and the grid's assistance."""
    numbers: list[NumberEntity] = [ChargeTarget(entry, "charge_target")]
    if has_surplus(entry.options):
        numbers.append(GridAssist(entry, "grid_assist"))
    async_add_entities(numbers)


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


class GridAssist(EvOptiChargeEntity, NumberEntity):
    """What the grid may add when the surplus is below the charger's minimum."""

    _attr_device_class = NumberDeviceClass.POWER
    _attr_native_min_value = 0
    _attr_native_max_value = MAX_GRID_ASSIST
    _attr_native_step = 0.1
    _attr_native_unit_of_measurement = UnitOfPower.KILO_WATT

    @property
    def native_value(self) -> float:
        """Return the grid's assistance."""
        return self._controller.grid_assist

    async def async_set_native_value(self, value: float) -> None:
        """Change the grid's assistance."""
        await self._controller.async_set(grid_assist=value)
