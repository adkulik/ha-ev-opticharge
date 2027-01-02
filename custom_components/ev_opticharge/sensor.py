"""Sensors of EV OptiCharge."""

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfElectricCurrent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .controller import EvOptiChargeConfigEntry
from .entity import EvOptiChargeEntity

STATUSES = [
    "off",
    "monitoring",
    "reducing",
    "waiting",
    "paused_overload",
    "paused_target",
    "paused_surplus",
    "no_data",
    "charger_offline",
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EvOptiChargeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensors."""
    async_add_entities(
        [TargetCurrent(entry, "target_current"), Status(entry, "status")]
    )


class TargetCurrent(EvOptiChargeEntity, SensorEntity):
    """The charger current that fits beside the house load."""

    _attr_device_class = SensorDeviceClass.CURRENT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE

    @property
    def native_value(self) -> int | None:
        """Return the target current."""
        return self._controller.decision.target


class Status(EvOptiChargeEntity, SensorEntity):
    """What the controller is doing."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATUSES
    # They change with every decision and only feed the dashboard card.
    _unrecorded_attributes = frozenset(
        {
            "phases",
            "phase_limit",
            "charger_min",
            "charger_max",
            "limit",
            "soc",
            "connected",
            "charging",
            "has_pause",
            "has_target",
            "has_surplus",
            "surplus_kw",
            "surplus_needed_kw",
            "restart_at",
            "version",
        }
    )

    @property
    def native_value(self) -> str:
        """Return the status."""
        return self._controller.decision.status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the load picture of the last decision."""
        return self._controller.view
