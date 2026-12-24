"""Control core of EV OptiCharge: plain Python, no Home Assistant imports."""

from dataclasses import dataclass, replace
from datetime import time
from math import ceil, floor

DEFAULT_VOLTAGE = 230.0
# Below this a voltage reading is not a plausible mains voltage.
MIN_PLAUSIBLE_VOLTAGE = 100.0
# Measured state of charge from which the battery counts as full.
FULL_SOC = 99.5
# How far, in percentage points, it has to drop to end a target pause.
TARGET_HYSTERESIS = 1.0
DAY_SECONDS = 24 * 60 * 60


@dataclass(frozen=True)
class Settings:
    """Configuration of the regulator; currents in amps, timings in seconds."""

    phase_limit: float = 16
    charger_min: int = 6
    charger_max: int = 16
    has_power: bool = False
    has_pause: bool = False
    overload_delay: float = 15
    raise_stable: float = 60
    raise_min_interval: float = 120
    readback_timeout: float = 120
    no_data_delay: float = 60
    min_before_pause: float = 30
    resume_free: float = 120
    min_pause: float = 180
    # Minimum gap between two overload reductions, used by the regulation step.
    reduce_guard: float = 20


@dataclass(frozen=True)
class Readings:
    """One snapshot of the inputs; None means the value is not available."""

    now: float
    currents: tuple[float | None, ...]
    voltages: tuple[float | None, ...] = ()
    limit: float | None = None  # charger limit as the charger reports it
    power_w: float | None = None
    power_at: float | None = None  # when power_w last updated
    connected: bool = True
    charging: bool = False
    allowed: bool | None = None  # pause switch: True = charging allowed
    soc: float | None = None
    soc_estimate: float | None = None
    car_charging: bool | None = None
    enabled: bool = True  # "Dynamic limit" switch
    to_target: bool = True  # "Charge to target" switch
    target_soc: float = 80


@dataclass(frozen=True)
class Memory:
    """What the regulator remembers between two steps; times as Readings.now."""

    over_since: float | None = None
    no_data_since: float | None = None
    no_data: bool = False
    wanted: int | None = None  # target seen, for stability timing
    wanted_since: float | None = None
    set_value: int | None = None  # last limit this integration sent or adopted
    set_at: float | None = None
    at_min_since: float | None = None
    free_since: float | None = None
    paused_overload: bool = False
    paused_overload_at: float | None = None
    paused_target: bool = False
    seen_limit: float | None = None  # last limit the charger reported
    confirmed_at: float | None = None  # since when it reports set_value
    reduced_at: float | None = None  # last overload reduction
    pause_request: bool | None = None  # unanswered: True pause, False resume
    pause_request_at: float | None = None
    # The switch showed the other state since the request, so a match is an answer.
    pause_request_opposed: bool = False
    resume_on_at: float | None = None  # first "on" since the first resume request
    resume_repeated: bool = False  # the one repeat after that "on" was sent
    min_sent_at: float | None = None  # first sending of an unconfirmed minimum
    allowed_for: float = 0  # how long the pause switch has read "allowed"
    allowed_at: float | None = None  # last reading, if it was "allowed"
    target_reset: bool = False  # switching "Charge to target" on was requested


@dataclass(frozen=True)
class Decision:
    """What to do now; None means leave as it is."""

    set_limit: int | None = None
    pause: bool | None = None  # True pause, False resume
    set_to_target: bool | None = None
    status: str = "off"
    target: int | None = None
    overload: bool = False
    events: tuple[str, ...] = ()


def _voltage(r: Readings, phase: int) -> float:
    """Return the measured voltage of a phase, or the default one."""
    voltage = r.voltages[phase] if phase < len(r.voltages) else None
    if voltage is None or voltage < MIN_PLAUSIBLE_VOLTAGE:
        return DEFAULT_VOLTAGE
    return voltage


def _charger_share(settings: Settings, r: Readings, phase: int) -> float:
    """Return the part of a phase current that the charger draws.

    An unknown share counts as 0, which can only lower the target current.
    """
    if not r.charging:
        return 0  # a power reading may still show the finished session
    if settings.has_power:
        if r.power_w is None:
            return 0
        return r.power_w / len(r.currents) / _voltage(r, phase)
    if r.limit is not None:
        return r.limit
    return 0


def house_load(settings: Settings, r: Readings) -> float | None:
    """Return the highest per-phase current used by everything but the charger."""
    if not r.currents:
        return None
    loads = []
    for phase, current in enumerate(r.currents):
        if current is None:
            return None
        loads.append(max(current - _charger_share(settings, r, phase), 0))
    return max(loads)


def phase_split(
    settings: Settings, r: Readings
) -> tuple[tuple[float | None, float | None, float | None], ...]:
    """Return (current, house load, charger share) for each phase.

    The share is the one the target current is computed with, but never more
    than the phase current. A phase without a reading has no split.
    """
    split: list[tuple[float | None, float | None, float | None]] = []
    for phase, current in enumerate(r.currents):
        if current is None:
            split.append((None, None, None))
            continue
        share = max(_charger_share(settings, r, phase), 0)
        charger = min(share, max(current, 0))
        split.append((current, current - charger, charger))
    return tuple(split)


def target_current(settings: Settings, r: Readings) -> int | None:
    """Return the charger limit that fits beside the house load."""
    load = house_load(settings, r)
    if load is None:
        return None
    free = floor(settings.phase_limit - load)
    return min(max(free, settings.charger_min), settings.charger_max)


def _excess(settings: Settings, r: Readings) -> float:
    """Return how far the highest known phase current is above the limit."""
    known = [current for current in r.currents if current is not None]
    # Rounded so that float noise cannot add an amp when rounding up.
    return round(max(known, default=0) - settings.phase_limit, 6)


def _data_missing(settings: Settings, r: Readings) -> bool:
    """Return whether a reading that regulation depends on is missing."""
    if not r.currents or None in r.currents:
        return True
    return settings.has_power and r.charging and r.power_w is None


def _reported_limit(r: Readings) -> int | None:
    """Return the charger's limit in the whole amps this integration sends."""
    return None if r.limit is None else floor(r.limit)


def _track_time(settings: Settings, r: Readings, m: Memory) -> Memory:
    """Update since when there is an overload, missing data and this target."""
    missing = _data_missing(settings, r)

    over_since = m.over_since
    if _excess(settings, r) > 0:
        if over_since is None:
            over_since = r.now
    elif not missing:  # a gap in the readings does not prove the overload over
        over_since = None

    no_data_since = None
    if missing:
        no_data_since = r.now if m.no_data_since is None else m.no_data_since
    no_data = missing and r.now - no_data_since >= settings.no_data_delay

    # A target from incomplete readings must not count as stable.
    wanted = None if missing else target_current(settings, r)
    wanted_since = m.wanted_since if wanted == m.wanted else r.now

    return replace(
        m,
        over_since=over_since,
        no_data_since=no_data_since,
        no_data=no_data,
        wanted=wanted,
        wanted_since=wanted_since,
    )


def _changed_by_hand(r: Readings, m: Memory) -> bool:
    """Return whether the charger moved to a limit this integration did not send."""
    return (
        r.limit is not None
        and m.seen_limit is not None
        and r.limit != m.seen_limit
        and _reported_limit(r) != m.set_value
    )


def _unapplied(r: Readings, m: Memory) -> bool:
    """Return whether the charger reports another limit than the one sent."""
    reported = _reported_limit(r)
    return None not in (m.set_value, reported) and m.set_value != reported


def _track_confirmation(r: Readings, m: Memory) -> Memory:
    """Update since when the charger reports the limit that was sent."""
    if r.limit is None:
        return m
    if m.set_value is None or _unapplied(r, m):
        return replace(m, confirmed_at=None)
    if m.confirmed_at is None:
        return replace(m, confirmed_at=r.now)
    return m


def _power_is_fresh(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether the power reading is recent enough to trust the target.

    A reading from before the charger applied the last limit does not match
    the phase currents any more, so the house load would come out wrong.
    """
    if not (settings.has_power and r.charging):
        return True
    # After the clock was set back a reading's age is not known.
    if r.power_at is None or r.power_at > r.now:
        return False
    if m.set_value is None:
        return True
    return m.confirmed_at is not None and r.power_at > m.confirmed_at


def _minimum(settings: Settings, r: Readings, m: Memory) -> int | None:
    """Return the minimum if it has to be sent to get or keep the charger there."""
    above = r.limit is not None and r.limit > settings.charger_min
    if m.set_value == settings.charger_min:
        needed = above and r.now - m.set_at >= settings.readback_timeout
    else:
        # A higher limit that was sent may still take effect.
        sent_above = (m.set_value or 0) > settings.charger_min
        unknown = r.limit is None and r.enabled
        needed = above or sent_above or unknown
    return settings.charger_min if needed else None


def _reduced(settings: Settings, r: Readings, m: Memory) -> int | None:
    """Return the lower limit for a lasting overload, None if there is none to send.

    The excess comes off the limit. The target can only lower it further, which
    matters when the car draws less than its limit: taking the excess off has no
    effect then. So it does no harm if the target rests on an old power reading.
    """
    expired = m.set_at is not None and r.now - m.set_at >= settings.readback_timeout
    if expired and _unapplied(r, m):
        return settings.charger_min  # the reported limit cannot be relied on
    if expired and r.limit is None and m.set_value == settings.charger_min:
        return settings.charger_min  # the command may have been lost
    if m.reduced_at is not None and r.now - m.reduced_at < settings.reduce_guard:
        return None
    reported = _reported_limit(r)
    base = m.set_value if reported is None else reported
    if base is None:
        return settings.charger_min
    lowered = base - ceil(_excess(settings, r))
    if m.wanted is not None:
        lowered = min(lowered, m.wanted)
    lowered = min(max(lowered, settings.charger_min), settings.charger_max)
    # Sending the same or a higher value again would only restart the read-back.
    current = m.set_value if _unapplied(r, m) else base
    return lowered if lowered < current else None


def _repeated(settings: Settings, r: Readings, m: Memory) -> int | None:
    """Return the limit to send again after the charger did not apply it."""
    if m.set_value < _reported_limit(r):
        # A value adopted from the charger may be outside the configured range.
        return min(max(m.set_value, settings.charger_min), settings.charger_max)
    # The room for a raise may be gone by now.
    if (
        m.wanted is None
        or m.over_since is not None
        or not _power_is_fresh(settings, r, m)
    ):
        return None
    return min(m.set_value, m.wanted)


def _towards_target(settings: Settings, r: Readings, m: Memory) -> int | None:
    """Return the target if the limit may move there now."""
    if m.wanted is None or m.over_since is not None:
        return None
    if r.now - m.wanted_since < settings.raise_stable:
        return None
    if m.set_at is not None and r.now - m.set_at < settings.raise_min_interval:
        return None
    reported = _reported_limit(r)
    current = m.set_value if reported is None else reported
    if current is None or m.wanted == current:
        return None
    uses_power = settings.has_power and r.charging
    if reported is None and (uses_power or m.wanted > current):
        return None
    if not _power_is_fresh(settings, r, m):
        return None
    return m.wanted


def _track_minimum(settings: Settings, r: Readings, m: Memory) -> Memory:
    """Update since when a minimum that was sent is waiting for confirmation.

    Unlike set_at this does not restart each time the minimum is sent again.
    """
    reported = _reported_limit(r)
    confirmed = reported is not None and reported <= settings.charger_min
    if m.set_value != settings.charger_min or confirmed:
        return replace(m, min_sent_at=None)
    if m.min_sent_at is None:
        return replace(m, min_sent_at=m.set_at)
    return m


def _at_minimum(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether the charger's limit cannot be lowered any further."""
    reported = _reported_limit(r)
    if reported is None:
        return m.set_value == settings.charger_min
    if reported <= settings.charger_min:
        return True
    # A charger that never confirms the minimum has no lower limit to offer.
    return (
        m.min_sent_at is not None and r.now - m.min_sent_at >= settings.readback_timeout
    )


def _has_room(settings: Settings, r: Readings) -> bool:
    """Return whether every phase has room for the charger at its minimum."""
    if not r.currents or None in r.currents:
        return False
    return _excess(settings, r) <= -settings.charger_min


def _track_pause_times(settings: Settings, r: Readings, m: Memory) -> Memory:
    """Update since when the charger is at its minimum and since when it has room."""
    m = _track_minimum(settings, r, m)
    at_min_since = free_since = None
    if _at_minimum(settings, r, m):
        at_min_since = r.now if m.at_min_since is None else m.at_min_since
    if _has_room(settings, r):
        free_since = r.now if m.free_since is None else m.free_since
    return replace(m, at_min_since=at_min_since, free_since=free_since)


def _request_timed_out(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether the pause switch had its time to follow the request."""
    return r.now - m.pause_request_at >= settings.readback_timeout


def _track_pause_switch(settings: Settings, r: Readings, m: Memory) -> Memory:
    """Compare the pause switch with what this integration asked for.

    The switch may show an old state for a moment, so charging only counts as
    allowed again once it has read so for the read-back timeout. Until then a
    pause stays ours, and a resume may have to be repeated.
    """
    if r.allowed is None:  # neither counts nor restarts the time
        return replace(m, allowed_at=None)

    if not r.allowed:
        m = replace(m, allowed_for=0, allowed_at=None)
        # A switch that never showed the other state may still follow an earlier
        # command, so its match only counts after the timeout.
        if m.pause_request and (
            m.pause_request_opposed or _request_timed_out(settings, r, m)
        ):
            return replace(m, pause_request=None)
        return m

    since_last = 0 if m.allowed_at is None else r.now - m.allowed_at
    m = replace(m, allowed_for=m.allowed_for + since_last, allowed_at=r.now)
    if m.pause_request:
        return replace(m, pause_request_opposed=True)
    if m.allowed_for < settings.readback_timeout:
        return m
    # Our resume is done, or someone else ended our pause.
    return replace(m, paused_overload=False, paused_target=False, pause_request=None)


def _track_resume(settings: Settings, r: Readings, m: Memory) -> Memory:
    """Drop a resume request once an "off" may be a pause of someone else.

    Until the switch has read "on" it is still our pause. From the first "on"
    the request lasts one more read-back timeout, for a switch that briefly
    shows an old state. While no car is connected and the switch cannot be read,
    the request ends at its own timeout.
    """
    if m.pause_request is not False:
        return replace(m, resume_on_at=None, resume_repeated=False)
    if m.resume_on_at is None and r.allowed:
        m = replace(m, resume_on_at=r.now)
    if m.resume_on_at is not None:
        ended = r.now - m.resume_on_at >= settings.readback_timeout
    else:
        lost = not r.connected and r.allowed is None
        ended = lost and _request_timed_out(settings, r, m)
    if ended:
        return replace(m, pause_request=None, resume_on_at=None, resume_repeated=False)
    return m


def _unanswered(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether the pause or resume request has to be sent again now."""
    if m.pause_request is None or r.allowed != m.pause_request:
        return False
    if m.resume_on_at is not None:
        # At once, as there may be no later step before the request ends.
        return not m.resume_repeated
    return _request_timed_out(settings, r, m)


def _overload_pause(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether the charger has to be paused for an overload."""
    if m.paused_overload:
        return not (
            m.free_since is not None
            and r.now - m.free_since >= settings.resume_free
            and r.now - m.paused_overload_at >= settings.min_pause
        )
    return (
        r.charging
        and _excess(settings, r) > 0
        and r.now - m.over_since >= settings.overload_delay
        and m.at_min_since is not None
        and r.now - m.at_min_since >= settings.min_before_pause
    )


def _target_pause(r: Readings, m: Memory) -> bool:
    """Return whether the charger has to be paused for the charge target."""
    if not r.to_target:
        return False
    known = [soc for soc in (r.soc, r.soc_estimate) if soc is not None]
    if not known:
        return m.paused_target
    if m.paused_target:
        return max(known) > r.target_soc - TARGET_HYSTERESIS
    charging = r.charging if r.car_charging is None else r.car_charging
    return charging and max(known) >= r.target_soc


def _update_pause(
    settings: Settings, r: Readings, m: Memory
) -> tuple[bool | None, list[str], Memory]:
    """Return the pause command to send, the events and the new memory."""
    m = _track_pause_times(settings, r, m)
    if not settings.has_pause:
        m = replace(m, paused_overload=False, paused_target=False, pause_request=None)
        return None, [], replace(m, allowed_at=None)

    m = _track_pause_switch(settings, r, m)
    m = _track_resume(settings, r, m)
    was_paused = m.paused_overload or m.paused_target
    if r.allowed is False and not was_paused and m.pause_request is None:
        return None, [], m  # paused by someone else

    events = []
    for_overload = r.connected and _overload_pause(settings, r, m)
    if for_overload != m.paused_overload:
        if r.connected:
            events.append("overload_paused" if for_overload else "overload_resumed")
        paused_at = r.now if for_overload else None
        m = replace(m, paused_overload=for_overload, paused_overload_at=paused_at)
    for_target = r.connected and _target_pause(r, m)
    if for_target and not m.paused_target:
        events.append("target_reached")
    m = replace(m, paused_target=for_target)

    pause = for_overload or for_target
    if pause == was_paused and not _unanswered(settings, r, m):
        return None, events, m
    if not r.connected and r.allowed is not False:
        # Nothing to resume that is known to be ours, now or later.
        return None, events, replace(m, pause_request=None)
    m = replace(
        m,
        pause_request=pause,
        pause_request_at=r.now,
        pause_request_opposed=r.allowed == pause,
        # Kept when a resume is repeated, so that the time is not extended.
        resume_on_at=None if pause else m.resume_on_at,
        resume_repeated=not pause and m.resume_on_at is not None,
        allowed_for=0,
    )
    return pause, events, m


def _update_target_reset(r: Readings, m: Memory) -> tuple[bool | None, Memory]:
    """Return True once when a full battery ends charging past the target."""
    if r.to_target or (r.soc is not None and r.soc < FULL_SOC):
        return None, replace(m, target_reset=False)
    if r.soc is None or m.target_reset:
        return None, m
    return True, replace(m, target_reset=True)


def step(settings: Settings, r: Readings, m: Memory) -> tuple[Decision, Memory]:
    """Return what to do for this snapshot, and the memory for the next one."""
    had_no_data = m.no_data
    m = _track_time(settings, r, m)
    events = []
    if m.no_data != had_no_data:
        events.append("no_data" if m.no_data else "data_restored")

    by_hand = _changed_by_hand(r, m)
    # Without a car too, so that the next one starts from the minimum.
    hold_minimum = not r.enabled or m.no_data or not r.connected
    if by_hand and not hold_minimum:
        m = replace(m, set_value=_reported_limit(r), set_at=r.now, confirmed_at=r.now)
    if r.limit is not None:
        m = replace(m, seen_limit=r.limit)
    m = _track_confirmation(r, m)

    overload = _excess(settings, r) > 0
    lasting = overload and r.now - m.over_since >= settings.overload_delay
    unapplied = _unapplied(r, m)
    timed_out = unapplied and r.now - m.set_at >= settings.readback_timeout

    value = None
    if hold_minimum:
        value = _minimum(settings, r, m)
    else:
        if lasting:
            value = _reduced(settings, r, m)
            if value is not None:
                m = replace(m, reduced_at=r.now)
        if value is None and timed_out:
            value = _repeated(settings, r, m)
            if value is None:
                # Give up the raise; a new one follows once it is allowed again.
                m = replace(m, set_value=_reported_limit(r), confirmed_at=r.now)
                events.append("limit_not_applied")
        if value is None and not unapplied:
            value = _towards_target(settings, r, m)

    if value is not None:
        if timed_out and not by_hand:
            events.append("limit_not_applied")
        m = replace(m, set_value=value, set_at=r.now, confirmed_at=None)

    pause, pause_events, m = _update_pause(settings, r, m)
    events.extend(pause_events)

    set_to_target, m = _update_target_reset(r, m)
    if set_to_target:
        events.append("target_reset")

    if not r.enabled:
        status = "off"
    elif not r.connected:
        status = "waiting"
    elif m.no_data:
        status = "no_data"
    elif lasting:
        status = "reducing"
    else:
        status = "monitoring"
    if status != "no_data":
        if m.paused_overload:
            status = "paused_overload"
        elif m.paused_target:
            status = "paused_target"

    decision = Decision(
        set_limit=value,
        pause=pause,
        set_to_target=set_to_target,
        status=status,
        target=target_current(settings, r),
        overload=overload,
        events=tuple(events),
    )
    return decision, m


def _seconds_after(since: time, until: time) -> int:
    """Return the whole seconds on a clock face from one time to the next."""
    hours = until.hour - since.hour
    minutes = hours * 60 + until.minute - since.minute
    return (minutes * 60 + until.second - since.second) % DAY_SECONDS


def window_step(
    use_window: bool,
    start: time,
    end: time,
    now: time,
    previous: time,
    enabled: bool,
    by_window: bool,
) -> tuple[bool, bool]:
    """Return (enabled, by_window) after the time from previous to now.

    by_window says that the window switched the dynamic limit on; the caller
    clears it when the user switches by hand. A boundary counts when it is
    later than previous and not later than now.
    """
    elapsed = _seconds_after(previous, now)
    # Times of day cannot tell a long gap from a clock that was set back, as at
    # the end of summer time, so more than half a day counts as set back.
    if not use_window or start == end or elapsed > DAY_SECONDS / 2:
        return enabled, by_window

    crossed = []
    for boundary, is_start in ((start, True), (end, False)):
        offset = _seconds_after(previous, boundary)
        if 0 < offset <= elapsed:
            crossed.append((offset, is_start))

    # In the order they passed, as a long gap can hold both.
    for _, is_start in sorted(crossed):
        if is_start and not enabled:
            enabled, by_window = True, True
        elif not is_start and by_window:
            enabled, by_window = False, False
    return enabled, by_window
