"""Runs the control core on the state of Home Assistant."""

import logging
from dataclasses import asdict
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.components.number import (
    ATTR_VALUE,
    SERVICE_SET_VALUE,
)
from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import (
    CONF_LIMIT_ENTITY,
    CONF_PAUSE_SWITCH,
    CONF_SOC_ESTIMATE_SENSOR,
    CONF_SOC_SENSOR,
    CONF_STATUS_SENSOR,
    DEFAULT_TARGET_SOC,
    DEFAULT_WINDOW_END,
    DEFAULT_WINDOW_START,
    DOMAIN,
    EVENT,
)
from .core import Decision, Memory, Readings, phase_split, step, window_step
from .readings import SourceReader, settings_from
from .storage import (
    LEARNED_ABOUT,
    UNSAVED_MEMORY,
    async_load_stored,
    entry_store,
    restart_timers,
    restore_learned,
    restore_memory,
    restore_values,
    switch_with_pause,
)

_LOGGER = logging.getLogger(__name__)

TICK = timedelta(seconds=10)
# Shorter than a tick, as each change postpones a write that is still waiting.
SAVE_DELAY = 1
# How old the stored time of the last window check may get.
WINDOW_SAVE_INTERVAL = 60 * 60
# A boundary of the time window that was missed for longer is not made up for.
MAX_WINDOW_GAP = 12 * 60 * 60

type EvOptiChargeConfigEntry = ConfigEntry[Controller]


def _amps(value: float | None) -> float | None:
    """Round a current for display."""
    return None if value is None else round(value, 1)


def _kilowatts(watts: float | None) -> float | None:
    """Return a power in kilowatts, rounded for display."""
    return None if watts is None else round(watts / 1000, 1)


class Controller:
    """Applies the core's decisions and keeps what it and the user set."""

    def __init__(self, hass: HomeAssistant, entry: EvOptiChargeConfigEntry) -> None:
        """Prepare a controller for an entry."""
        self._hass = hass
        self._entry = entry
        # Kept, as the entry's options change before it is reloaded.
        self._options = entry.options
        self._settings = settings_from(self._options)
        self._reader = SourceReader(hass, self._options)
        self._store = entry_store(hass, entry.entry_id)
        self._memory = Memory()
        self._updated_at: float | None = None
        self._saved: dict[str, Any] | None = None
        self._cancel_tick: CALLBACK_TYPE | None = None
        self._logged_failures: set[tuple[str, type[Exception]]] = set()

        # Sent after each decision.
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.decision = Decision()
        # The load picture of the last decision, shown by the status sensor.
        self._version: str | None = None
        self._view_failed = False
        # When the charger was last told to pause; not kept over a restart.
        self._pause_sent_at: float | None = None
        self.view: dict[str, Any] = self._view(None)
        self.enabled = True
        self.to_target = True
        self.target_soc: float = DEFAULT_TARGET_SOC
        self.surplus = False
        self.grid_assist: float = 0  # in kilowatts
        self.use_window = False
        self.window_start: time = DEFAULT_WINDOW_START
        self.window_end: time = DEFAULT_WINDOW_END
        # Whether the window switched the dynamic limit on.
        self.by_window = False
        self.window_checked: float = dt_util.utcnow().timestamp()

    async def async_start(self) -> None:
        """Load the stored state, take the first decision and start the tick."""
        integration = await async_get_integration(self._hass, DOMAIN)
        self._version = str(integration.version) if integration.version else None
        stored = await async_load_stored(self._store)
        paused = switch_with_pause(stored, self._options)
        if paused is not None and paused != self._options.get(CONF_PAUSE_SWITCH):
            self._call(SWITCH_DOMAIN, SERVICE_TURN_ON, paused, {})
        now = dt_util.utcnow().timestamp()
        self._memory = restore_memory(stored, self._options, now)
        for name, value in restore_values(stored).items():
            setattr(self, name, value)
        self._reader.restore(*restore_learned(stored, self._options, now))
        # Raised again, as Home Assistant keeps the issue only while it runs.
        if self.learned_states:
            self._raise_issue(self.learned_states[-1])
        else:
            ir.async_delete_issue(self._hass, DOMAIN, self._issue_id)
        self._update()
        self._cancel_tick = async_track_time_interval(self._hass, self._tick, TICK)

    async def async_stop(self) -> None:
        """Stop deciding and store the state."""
        if self._cancel_tick is not None:
            self._cancel_tick()
            self._cancel_tick = None
        await self._store.async_save(self._data())

    async def async_set(self, **changes: Any) -> None:
        """Change values the user controls and act on them at once."""
        # First, so that a boundary that just passed cannot undo the change.
        self._check_window()
        if "enabled" in changes:
            self.by_window = False
        for name, value in changes.items():
            setattr(self, name, value)
        self._update()

    def _view(self, readings: Readings | None) -> dict[str, Any]:
        """Return what the decision was taken on, for display."""
        settings = self._settings
        has_soc = bool(
            self._options.get(CONF_SOC_SENSOR)
            or self._options.get(CONF_SOC_ESTIMATE_SENSOR)
        )
        has_status = CONF_STATUS_SENSOR in self._options
        view: dict[str, Any] = {
            "phases": [],
            "phase_limit": settings.phase_limit,
            "charger_min": settings.charger_min,
            "charger_max": settings.charger_max,
            "limit": None,
            "soc": None,
            "connected": None,
            "charging": None,
            "has_pause": settings.has_pause,
            "has_target": settings.has_pause and has_soc,
            "has_surplus": settings.has_surplus,
            "surplus_kw": None,
            "surplus_needed_kw": None,
            "restart_at": None,
            "version": self._version,
        }
        if readings is None:
            return view
        levels = [
            level
            for level in (readings.soc, readings.soc_estimate)
            if level is not None
        ]
        view |= {
            "phases": [
                {
                    "current": _amps(current),
                    "house": _amps(house),
                    "charger": _amps(charger),
                }
                for current, house, charger in phase_split(settings, readings)
            ],
            "limit": _amps(readings.limit),
            "soc": max(levels) if levels else None,
            # Without a status sensor both are assumptions, not readings.
            "connected": readings.connected if has_status else None,
            "charging": readings.charging if has_status else None,
            "surplus_kw": _kilowatts(self.decision.surplus_w),
            "surplus_needed_kw": _kilowatts(self.decision.surplus_needed_w),
            "restart_at": (
                None
                if self.decision.restart_at is None
                else dt_util.utc_from_timestamp(self.decision.restart_at).isoformat()
            ),
        }
        return view

    @callback
    def _tick(self, _now: datetime) -> None:
        """Handle the regular check."""
        self._update()

    @callback
    def _update(self) -> None:
        """Take a decision on the current states and apply it."""
        self._check_window()
        now = dt_util.utcnow().timestamp()
        if self._updated_at is not None and now < self._updated_at:
            # The clock was set back; times in the future would hold up reactions.
            self._memory = restart_timers(self._memory, now)
        self._updated_at = now
        memory = self._memory
        readings = self._reader.read(
            now,
            # A resume that waits for its answer is no pause.
            paused_at=(
                self._pause_sent_at
                if memory.paused_overload
                or memory.paused_target
                or memory.paused_surplus
                or memory.pause_request is True
                else None
            ),
            enabled=self.enabled,
            to_target=self.to_target,
            target_soc=self.target_soc,
            surplus=self.surplus,
            grid_assist_w=self.grid_assist * 1000,
        )
        self.decision, self._memory = step(self._settings, readings, self._memory)
        self._apply(self.decision)
        if self._reader.newly_learned is not None:
            self._report_learned(self._reader.newly_learned)
        self._save_changes()
        # Last and guarded: showing must never hold up what was decided.
        try:
            self.view = self._view(readings)
        except Exception:
            if not self._view_failed:
                self._view_failed = True
                _LOGGER.exception("The load picture could not be built")
        async_dispatcher_send(self._hass, self.signal)

    @callback
    def _check_window(self) -> None:
        """Switch the dynamic limit when the time window starts or ends."""
        now = dt_util.utcnow().timestamp()
        previous, self.window_checked = self.window_checked, now
        if not 0 <= now - previous <= MAX_WINDOW_GAP:
            return
        self.enabled, self.by_window = window_step(
            self.use_window,
            self.window_start,
            self.window_end,
            dt_util.as_local(dt_util.utc_from_timestamp(now)).time(),
            dt_util.as_local(dt_util.utc_from_timestamp(previous)).time(),
            self.enabled,
            self.by_window,
        )

    def _data(self) -> dict[str, Any]:
        """Return what to store."""
        return {
            "enabled": self.enabled,
            "to_target": self.to_target,
            "target_soc": self.target_soc,
            "surplus": self.surplus,
            "grid_assist": self.grid_assist,
            "use_window": self.use_window,
            "window_start": self.window_start.isoformat(),
            "window_end": self.window_end.isoformat(),
            "by_window": self.by_window,
            "window_checked": self.window_checked,
            # The entities that the memory is about.
            CONF_PAUSE_SWITCH: self._options.get(CONF_PAUSE_SWITCH),
            CONF_LIMIT_ENTITY: self._options[CONF_LIMIT_ENTITY],
            "memory": asdict(self._memory),
            # What the learned states are about, and those states.
            **{key: self._options.get(key) for key in LEARNED_ABOUT},
            "learned_states": list(self._reader.learned),
            "doubtful_unplugs": {
                state: list(times) for state, times in self._reader.doubts.items()
            },
        }

    @property
    def learned_states(self) -> tuple[str, ...]:
        """Return the states treated as connected without being configured so."""
        return self._reader.learned

    @property
    def _issue_id(self) -> str:
        """Return the ID of the repair issue about incomplete states."""
        return f"states_incomplete_{self._entry.entry_id}"

    @callback
    def _report_learned(self, state: str) -> None:
        """Tell the user that a state had to be learned as connected."""
        self._hass.bus.async_fire(
            EVENT,
            {
                "type": "states_incomplete",
                "entry_id": self._entry.entry_id,
                "state": state,
            },
        )
        self._raise_issue(state)

    @callback
    def forget_learned(self) -> None:
        """Forget the states that were learned as connected."""
        self._reader.restore((), {})
        ir.async_delete_issue(self._hass, DOMAIN, self._issue_id)
        self._save_changes()

    @callback
    def _raise_issue(self, state: str) -> None:
        """Show the repair issue that names a learned state."""
        ir.async_create_issue(
            self._hass,
            DOMAIN,
            self._issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="states_incomplete",
            translation_placeholders={"state": state},
        )

    @callback
    def _save_changes(self) -> None:
        """Store the state soon if more than the passing time changed it."""
        data = self._data()
        data["window_checked"] //= WINDOW_SAVE_INTERVAL
        if not self.use_window:
            del data["window_checked"]
        for name in UNSAVED_MEMORY:
            del data["memory"][name]
        if data != self._saved:
            self._saved = data
            self._store.async_delay_save(self._data, SAVE_DELAY)

    @callback
    def _apply(self, decision: Decision) -> None:
        """Carry out a decision."""
        if decision.set_to_target is not None:
            self.to_target = decision.set_to_target
        if decision.set_limit is not None:
            self._call(
                NUMBER_DOMAIN,
                SERVICE_SET_VALUE,
                self._options[CONF_LIMIT_ENTITY],
                {ATTR_VALUE: decision.set_limit},
            )
        if decision.pause is not None:
            if decision.pause:
                self._pause_sent_at = dt_util.utcnow().timestamp()
            service = SERVICE_TURN_OFF if decision.pause else SERVICE_TURN_ON
            self._call(SWITCH_DOMAIN, service, self._options[CONF_PAUSE_SWITCH], {})
        for event in decision.events:
            self._hass.bus.async_fire(
                EVENT, {"type": event, "entry_id": self._entry.entry_id}
            )

    @callback
    def _call(
        self, domain: str, service: str, entity_id: str, data: dict[str, Any]
    ) -> None:
        """Call a service on an entity without waiting for it.

        Each call has its own task, so that a slow or failing one holds up
        neither the next decision nor a pause.
        """
        data = {ATTR_ENTITY_ID: entity_id, **data}
        self._entry.async_create_task(
            self._hass, self._async_call(domain, service, data)
        )

    async def _async_call(
        self, domain: str, service: str, data: dict[str, Any]
    ) -> None:
        """Call a service; a failure is left to the core, which repeats commands."""
        name = f"{domain}.{service}"
        try:
            await self._hass.services.async_call(domain, service, data, blocking=True)
        except Exception as err:  # noqa: BLE001 - any integration may be behind it
            failure = (name, type(err))
            if failure not in self._logged_failures:
                self._logged_failures.add(failure)
                _LOGGER.warning(
                    "Calling %s for %s failed: %r", name, data[ATTR_ENTITY_ID], err
                )
        else:
            self._logged_failures = {
                failure for failure in self._logged_failures if failure[0] != name
            }
