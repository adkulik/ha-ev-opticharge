"""Stores what has to survive a restart, and repairs it when it is loaded."""

import logging
from collections.abc import Mapping
from dataclasses import fields, replace
from datetime import time
from math import isfinite
from typing import Any, get_args

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    CONF_CHARGING_STATES,
    CONF_CONNECTED_STATES,
    CONF_LIMIT_ENTITY,
    CONF_OFFLINE_STATES,
    CONF_PAUSE_SWITCH,
    CONF_STATUS_SENSOR,
    DOMAIN,
    MAX_GRID_ASSIST,
    MAX_TARGET_SOC,
    MIN_TARGET_SOC,
)
from .core import Memory

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1

# Timers of something that lasts without a break. They start over after a
# restart or when the clock is set back, because the time in between is unknown.
CONTINUOUS_TIMERS = (
    "over_since",
    "offline_since",
    "at_min_since",
    "free_since",
    "allowed_at",
    "wanted",
    "wanted_since",
    "surplus_w",
    "surplus_at",
    "enough_since",
    "short_since",
)
# Changes of these alone are not worth writing.
UNSAVED_MEMORY = {*CONTINUOUS_TIMERS, "allowed_for"}
# What the memory says about one entity and not about another one.
MEMORY_OF_ENTITY = {
    CONF_PAUSE_SWITCH: {
        "paused_overload",
        "paused_overload_at",
        "paused_target",
        "paused_surplus",
        "pause_started_at",
        "pause_ended_at",
        "pause_length",
        "pause_request",
        "pause_request_at",
        "pause_request_opposed",
        "resume_on_at",
        "resume_repeated",
        "allowed_for",
        "allowed_at",
    },
    CONF_LIMIT_ENTITY: {
        "set_value",
        "set_at",
        "seen_limit",
        "confirmed_at",
        "min_sent_at",
        "reduced_at",
    },
}


def entry_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Return the store of an entry."""
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")


async def async_load_stored(store: Store[dict[str, Any]]) -> dict[str, Any]:
    """Return what is stored, or nothing if it cannot be used.

    Regulation has to start in any case, so no failure may get out.
    """
    try:
        stored = await store.async_load()
    except Exception:
        _LOGGER.exception("Loading %s failed, starting with defaults", store.key)
        return {}
    if stored is None:
        return {}
    if not isinstance(stored, dict):
        _LOGGER.error("The content of %s is damaged, starting with defaults", store.key)
        return {}
    return stored


def _stored_memory(stored: dict[str, Any]) -> dict[str, Any]:
    """Return the stored memory as it is, empty if it is damaged."""
    memory = stored.get("memory")
    return memory if isinstance(memory, dict) else {}


def switch_with_pause(stored: dict[str, Any], options: Mapping[str, Any]) -> str | None:
    """Return the switch on which this integration holds a pause, if any.

    An unanswered request counts too, as the switch may still be off.
    """
    memory = _stored_memory(stored)
    if not (
        memory.get("paused_overload") is True
        or memory.get("paused_target") is True
        or memory.get("paused_surplus") is True
        or isinstance(memory.get("pause_request"), bool)
    ):
        return None
    switch = stored.get(CONF_PAUSE_SWITCH, options.get(CONF_PAUSE_SWITCH))
    return switch if isinstance(switch, str) else None


def _fits(value: Any, kind: Any) -> bool:
    """Return whether a stored value has the type of a field."""
    kinds = get_args(kind) or (kind,)
    if type(value) in (int, float) and float in kinds:
        return isfinite(value)
    return type(value) in kinds


def restart_timers(memory: Memory, now: float) -> Memory:
    """Return the memory in a form that fits the time it is now.

    A time in the future becomes now, so that the waiting time it stands for
    starts over, and so do the timers of what lasts without a break.
    """
    clamped = {}
    for field in fields(Memory):
        value = getattr(memory, field.name)
        if field.name.endswith(("_at", "_since")) and value is not None:
            clamped[field.name] = min(value, now)
    return replace(memory, **{**clamped, **dict.fromkeys(CONTINUOUS_TIMERS)})


def restore_memory(
    stored: dict[str, Any], options: Mapping[str, Any], now: float
) -> Memory:
    """Return the stored memory in a form that the core can continue with.

    What it says about an entity that is not configured any more is dropped.
    A time that is missing becomes now, like one in the future.
    """
    data = _stored_memory(stored)
    for key, names in MEMORY_OF_ENTITY.items():
        if key in stored and stored[key] != options.get(key):
            data = {name: value for name, value in data.items() if name not in names}
    values = {
        field.name: data[field.name]
        for field in fields(Memory)
        if field.name in data and _fits(data[field.name], field.type)
    }
    memory = restart_timers(Memory(**values), now)

    if memory.set_value is not None and memory.set_at is None:
        memory = replace(memory, set_at=now)
    if memory.paused_overload and memory.paused_overload_at is None:
        memory = replace(memory, paused_overload_at=now)
    held = memory.paused_overload or memory.paused_surplus
    if held and memory.pause_started_at is None:
        # Not stored before 0.4.0.
        memory = replace(memory, pause_started_at=memory.paused_overload_at or now)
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
        for name in ("enabled", "to_target", "surplus", "use_window", "by_window")
        if isinstance(data.get(name), bool)
    }
    target_soc = data.get("target_soc")
    if _fits(target_soc, float) and MIN_TARGET_SOC <= target_soc <= MAX_TARGET_SOC:
        values["target_soc"] = target_soc
    grid_assist = data.get("grid_assist")
    if _fits(grid_assist, float) and 0 <= grid_assist <= MAX_GRID_ASSIST:
        values["grid_assist"] = grid_assist
    for name in ("window_start", "window_end"):
        if (parsed := _parse_time(data.get(name))) is not None:
            values[name] = parsed
    if _fits(data.get("window_checked"), float):
        values["window_checked"] = data["window_checked"]
    return values


# What the learned states are about; they are forgotten when one changes.
LEARNED_ABOUT = (
    CONF_STATUS_SENSOR,
    CONF_CONNECTED_STATES,
    CONF_CHARGING_STATES,
    CONF_OFFLINE_STATES,
)


def restore_learned(
    stored: dict[str, Any], options: Mapping[str, Any], now: float
) -> tuple[tuple[str, ...], dict[str, tuple[float, ...]]]:
    """Return the learned states and the open doubts that can still be used."""
    if any(stored.get(key) != options.get(key) for key in LEARNED_ABOUT):
        return (), {}
    learned = stored.get("learned_states")
    if not isinstance(learned, list) or not all(isinstance(s, str) for s in learned):
        learned = []
    doubts = stored.get("doubtful_unplugs")
    if not isinstance(doubts, dict):
        doubts = {}
    usable = {
        state: tuple(min(t, now) for t in times)
        for state, times in doubts.items()
        if isinstance(state, str)
        and isinstance(times, list)
        and all(_fits(t, float) for t in times)
    }
    return tuple(dict.fromkeys(learned)), usable
