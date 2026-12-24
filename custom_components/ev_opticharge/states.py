"""Collects the states that a sensor can show, to choose from during setup."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, split_entity_id
from homeassistant.util import dt as dt_util

_LOGGER = logging.getLogger(__name__)

HISTORY_DAYS = 14
MAX_HISTORY_ROWS = 2000
MAX_STATES = 50
# They say that the state is not known, not what it is.
NOT_STATES = {STATE_UNKNOWN, STATE_UNAVAILABLE, ""}


@dataclass(frozen=True)
class KnownStates:
    """The states to offer for a sensor."""

    states: list[str]
    current: str | None
    history_read: bool


async def _async_recorded_states(
    hass: HomeAssistant, entity_id: str
) -> list[str] | None:
    """Return the states recorded in the last days, None if they cannot be read."""
    if "recorder" not in hass.config.components:
        return None
    # Imported here, as the recorder does not have to be there.
    from homeassistant.components import recorder
    from homeassistant.components.recorder import history

    start = dt_util.utcnow() - timedelta(days=HISTORY_DAYS)
    try:
        changes = await recorder.get_instance(hass).async_add_executor_job(
            lambda: history.state_changes_during_period(
                hass,
                start,
                None,
                entity_id,
                no_attributes=True,
                descending=True,
                limit=MAX_HISTORY_ROWS,
                include_start_time_state=False,
            )
        )
    except Exception:
        _LOGGER.exception("Reading the history of %s failed", entity_id)
        return None
    return [state.state for state in changes.get(entity_id, [])]


async def async_known_states(
    hass: HomeAssistant, entity_id: str, saved: Iterable[str] = ()
) -> KnownStates:
    """Return what the sensor says it can show, shows, has shown and was set to."""
    state = hass.states.get(entity_id)
    own: list[str] = []
    current = None
    if state is not None:
        options = state.attributes.get("options")
        if isinstance(options, list):
            own += [option for option in options if isinstance(option, str)]
        if state.state not in NOT_STATES:
            current = state.state
    if split_entity_id(entity_id)[0] == "binary_sensor":
        own += [STATE_ON, STATE_OFF]
    recorded = await _async_recorded_states(hass, entity_id)

    def tidy(texts: Iterable[str]) -> list[str]:
        stripped = (text.strip() for text in texts)
        return list(dict.fromkeys(text for text in stripped if text not in NOT_STATES))

    # The present state and what was saved are always offered; the bound cuts
    # what the sensor merely could show or once showed.
    kept = tidy([*([current] if current else []), *saved])
    others = [text for text in tidy([*own, *(recorded or [])]) if text not in kept]
    room = max(MAX_STATES - len(kept), 0)
    shown = set(others[:room]) | set(kept)
    order = tidy([*own, *([current] if current else []), *(recorded or []), *saved])
    return KnownStates(
        [text for text in order if text in shown], current, recorded is not None
    )
