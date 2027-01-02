"""Reads the configured entities into the control core's settings and readings."""

from collections.abc import Mapping
from math import isfinite
from typing import Any

from homeassistant.const import (
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.util.unit_conversion import (
    BaseUnitConverter,
    ElectricCurrentConverter,
    ElectricPotentialConverter,
    PowerConverter,
)

from .const import (
    CONF_CAR_CHARGING_STATES,
    CONF_CAR_STATE_SENSOR,
    CONF_CHARGER_MAX,
    CONF_CHARGER_MIN,
    CONF_CHARGING_STATES,
    CONF_CONNECTED_STATES,
    CONF_CURRENT_SENSORS,
    CONF_GRID_EXPORT_SENSOR,
    CONF_GRID_INVERTED,
    CONF_GRID_POWER_SENSOR,
    CONF_LIMIT_ENTITY,
    CONF_MIN_PAUSE,
    CONF_OFFLINE_STATES,
    CONF_PAUSE_SWITCH,
    CONF_PHASE_LIMIT,
    CONF_POWER_SENSOR,
    CONF_SOC_ESTIMATE_SENSOR,
    CONF_SOC_SENSOR,
    CONF_STATUS_SENSOR,
    CONF_SURPLUS_PHASES,
    CONF_VOLTAGE_SENSORS,
    DEFAULT_MIN_PAUSE,
)
from .core import Readings, Settings


def has_surplus(options: Mapping[str, Any]) -> bool:
    """Return whether everything that surplus charging needs is set up."""
    needed = (CONF_GRID_POWER_SENSOR, CONF_POWER_SENSOR, CONF_PAUSE_SWITCH)
    return all(key in options for key in needed)


def settings_from(options: Mapping[str, Any]) -> Settings:
    """Return the core's settings for the options of an entry."""
    return Settings(
        phase_limit=options[CONF_PHASE_LIMIT],
        charger_min=options[CONF_CHARGER_MIN],
        charger_max=options[CONF_CHARGER_MAX],
        has_power=CONF_POWER_SENSOR in options,
        has_pause=CONF_PAUSE_SWITCH in options,
        min_pause=options.get(CONF_MIN_PAUSE, DEFAULT_MIN_PAUSE) * 60,
        has_surplus=has_surplus(options),
        surplus_phases=options.get(
            CONF_SURPLUS_PHASES, len(options[CONF_CURRENT_SENSORS])
        ),
    )


def _number(
    state: State | None,
    converter: type[BaseUnitConverter] | None = None,
    unit: str | None = None,
) -> float | None:
    """Return the number a state holds, in the given unit; None if it has none.

    A state without a unit is taken to be in the given one.
    """
    if state is None:
        return None
    try:
        value = float(state.state)
    except ValueError:  # includes unknown and unavailable
        return None
    if not isfinite(value):
        return None
    reported = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    if converter is None or reported in (None, unit):
        return value
    if reported not in converter.VALID_UNITS:
        return None
    return converter.convert(value, reported, unit)


# A state that follows this integration's pause this often within this time
# (seconds) is taken to mean that the car is still connected.
DOUBTS_TO_LEARN = 3
DOUBT_WINDOW = 30 * 60
# How long after a pause command a new charger state counts as its answer.
PAUSE_ANSWER = 5 * 60


class SourceReader:
    """Takes snapshots of the configured entities."""

    def __init__(self, hass: HomeAssistant, options: Mapping[str, Any]) -> None:
        """Remember where to read."""
        self._hass = hass
        self._options = options
        self._phase_limit = options[CONF_PHASE_LIMIT]
        # Last known (connected, charging) and the status text it came from.
        self._charger_status: tuple[bool, bool] | None = None
        self._status_text: str | None = None
        # States that are not configured as connected but treated so, as they
        # kept following this integration's own pause; see _doubt.
        self.learned: tuple[str, ...] = ()
        self.doubts: dict[str, tuple[float, ...]] = {}
        # The state that the last read learned, if it learned one.
        self.newly_learned: str | None = None

    def restore(
        self, learned: tuple[str, ...], doubts: dict[str, tuple[float, ...]]
    ) -> None:
        """Take over what was learned before a restart."""
        self.learned = learned
        self.doubts = doubts

    def read(self, now: float, *, paused_at: float | None, **controls: Any) -> Readings:
        """Return a snapshot; controls are the fields the user sets.

        paused_at is when this integration last told the charger to pause, if
        that pause is still wanted; None if it is not pausing the charger.
        """
        self.newly_learned = None
        options = self._options
        allowed = self._read_allowed()
        currents = tuple(
            _number(
                self._hass.states.get(entity_id),
                ElectricCurrentConverter,
                UnitOfElectricCurrent.AMPERE,
            )
            for entity_id in options[CONF_CURRENT_SENSORS]
        )
        voltages = tuple(
            _number(
                self._hass.states.get(entity_id),
                ElectricPotentialConverter,
                UnitOfElectricPotential.VOLT,
            )
            for entity_id in options.get(CONF_VOLTAGE_SENSORS, ())
        )
        power = self._state(CONF_POWER_SENSOR)
        power_w = _number(power, PowerConverter, UnitOfPower.WATT)
        connected, charging = self._read_charger_status(
            currents, allowed, now, paused_at
        )
        reported = [
            state.last_reported.timestamp()
            for entity_id in options[CONF_CURRENT_SENSORS]
            if (state := self._hass.states.get(entity_id)) is not None
        ]
        return Readings(
            now=now,
            currents=currents,
            currents_at=min(reported, default=None),
            voltages=voltages,
            limit=_number(self._state(CONF_LIMIT_ENTITY)),
            power_w=power_w,
            power_at=None if power_w is None else power.last_reported.timestamp(),
            connected=connected,
            charging=charging,
            offline=self._read_offline(),
            allowed=allowed,
            soc=_number(self._state(CONF_SOC_SENSOR)),
            soc_estimate=_number(self._state(CONF_SOC_ESTIMATE_SENSOR)),
            car_charging=self._read_car_charging(),
            grid_w=self._read_grid_power(),
            **controls,
        )

    def _state(self, key: str) -> State | None:
        """Return the state of a configured entity, None if there is none."""
        entity_id = self._options.get(key)
        return None if entity_id is None else self._hass.states.get(entity_id)

    def _read_grid_power(self) -> float | None:
        """Return the net power taken from the grid, negative while exporting."""
        power = _number(
            self._state(CONF_GRID_POWER_SENSOR), PowerConverter, UnitOfPower.WATT
        )
        if power is None:
            return None
        if CONF_GRID_EXPORT_SENSOR in self._options:
            export = _number(
                self._state(CONF_GRID_EXPORT_SENSOR), PowerConverter, UnitOfPower.WATT
            )
            return None if export is None else power - export
        return -power if self._options.get(CONF_GRID_INVERTED) else power

    def _known(self, key: str) -> str | None:
        """Return the state text of a configured entity, None if it is not known."""
        state = self._state(key)
        if state is None or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        return state.state

    def _doubt(self, status: str, now: float) -> bool:
        """Count a pause that reads as unplugging; return whether to disbelieve it.

        A charger may show a state while paused that is not configured as
        connected. The pause then ends as if the car were unplugged, charging
        starts and is paused again, without end. The same state following a
        pause of this integration three times within half an hour is taken as
        that mistake: from then on the state counts as connected.
        """
        recent = tuple(t for t in self.doubts.get(status, ()) if now - t < DOUBT_WINDOW)
        recent += (now,)
        if len(recent) < DOUBTS_TO_LEARN:
            self.doubts = {**self.doubts, status: recent}
            return False
        self.doubts = {s: t for s, t in self.doubts.items() if s != status}
        self.learned += (status,)
        self.newly_learned = status
        return True

    def _read_charger_status(
        self,
        currents: tuple[float | None, ...],
        allowed: bool | None,
        now: float,
        paused_at: float | None,
    ) -> tuple[bool, bool]:
        """Return whether a car is connected and whether it is charging."""
        if CONF_STATUS_SENSOR not in self._options:
            # Assumed, but not while paused: the charger draws nothing then.
            return True, allowed is not False

        status = self._known(CONF_STATUS_SENSOR)
        # An offline state says nothing about the car, so the last one is kept.
        if status is not None and not self._says_offline(status):
            charging = status in self._options.get(CONF_CHARGING_STATES, ())
            connected = (
                charging
                or status in self._options.get(CONF_CONNECTED_STATES, ())
                or status in self.learned
            )
            was_connected = self._charger_status is not None and self._charger_status[0]
            # Only a state that comes soon after the pause is its answer; an
            # unplugging hours into a pause is just that.
            answers_pause = paused_at is not None and now - paused_at <= PAUSE_ANSWER
            if (
                not connected
                and answers_pause
                and was_connected
                and status != self._status_text
            ):
                connected = self._doubt(status, now)
            self._charger_status = (connected, charging)
            self._status_text = status
        if self._charger_status is not None:
            return self._charger_status

        # Not known yet. Counting the charger's current as house load can only
        # lower the target, but an overload may only be paused while charging.
        overload = any(
            current is not None and current > self._phase_limit for current in currents
        )
        return True, overload

    def _says_offline(self, status: str | None) -> bool:
        """Return whether a charger state means that it cannot be reached."""
        return status in self._options.get(CONF_OFFLINE_STATES, ())

    def _read_offline(self) -> bool:
        """Return whether the charger cannot be reached right now.

        A status that is known decides: the limit entity of some chargers is
        unavailable just because no car is connected.
        """
        status = self._known(CONF_STATUS_SENSOR)
        if status is not None:
            return self._says_offline(status)
        limit = self._state(CONF_LIMIT_ENTITY)
        return limit is None or limit.state == STATE_UNAVAILABLE

    def _read_allowed(self) -> bool | None:
        """Return whether the pause switch allows charging."""
        return {STATE_ON: True, STATE_OFF: False}.get(self._known(CONF_PAUSE_SWITCH))

    def _read_car_charging(self) -> bool | None:
        """Return whether the car says that it is charging."""
        state = self._known(CONF_CAR_STATE_SENSOR)
        if state is None:
            return None
        return state in self._options.get(CONF_CAR_CHARGING_STATES, ())
