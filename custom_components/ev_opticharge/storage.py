"""Stores what has to survive a restart, and repairs it when it is loaded."""

from dataclasses import fields, replace
from datetime import time
from math import isfinite
from typing import Any, get_args

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN, MAX_TARGET_SOC, MIN_TARGET_SOC
from .core import Memory

STORAGE_VERSION = 1

# Timers of something that lasts without a break. They start over after a
# restart, because nothing is known about the time in between.
CONTINUOUS_TIMERS = (
    "over_since",
    "at_min_since",
    "free_since",
    "allowed_at",
    "wanted",
    "wanted_since",
)
# Changes of these alone are not worth writing.
UNSAVED_MEMORY = {*CONTINUOUS_TIMERS, "allowed_for"}


def entry_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of an entry."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


def _fits(value: Any, kind: Any) -> bool:
    """Return whether a stored value has the type of a field."""
    kinds = get_args(kind) or (kind,)
    if type(value) in (int, float) and float in kinds:
        return isfinite(value)
    return type(value) in kinds


def restore_memory(data: dict[str, Any], now: float) -> Memory:
    """Return the stored memory in a form that the core can continue with.

    A time that is missing or in the future becomes now, so that the waiting
    time it stands for starts over.
    """
    values = {
        field.name: data[field.name]
        for field in fields(Memory)
        if field.name in data and _fits(data[field.name], field.type)
    }
    for name, value in values.items():
        if name.endswith(("_at", "_since")) and value is not None:
            values[name] = min(value, now)
    memory = replace(Memory(**values), **dict.fromkeys(CONTINUOUS_TIMERS))

    if memory.set_value is not None and memory.set_at is None:
        memory = replace(memory, set_at=now)
    if memory.paused_overload and memory.paused_overload_at is None:
        memory = replace(memory, paused_overload_at=now)
    if memory.pause_request is not None and memory.pause_request_at is None:
        memory = replace(memory, pause_request_at=now)
    return memory


def _parse_time(value: Any) -> time | None:
    """Return a stored time of day, None if it is not one."""
    try:
        return time.fromisoformat(value)
    except TypeError, ValueError:
        return None


def restore_values(data: dict[str, Any]) -> dict[str, Any]:
    """Return the stored values of the controller that can be used."""
    values = {
        name: data[name]
        for name in ("enabled", "to_target", "use_window", "by_window")
        if isinstance(data.get(name), bool)
    }
    target_soc = data.get("target_soc")
    if _fits(target_soc, float) and MIN_TARGET_SOC <= target_soc <= MAX_TARGET_SOC:
        values["target_soc"] = target_soc
    for name in ("window_start", "window_end"):
        if (parsed := _parse_time(data.get(name))) is not None:
            values[name] = parsed
    if _fits(data.get("window_checked"), float):
        values["window_checked"] = data["window_checked"]
    return values
