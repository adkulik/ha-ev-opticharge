"""Control core of EV OptiCharge: plain Python, no Home Assistant imports."""

from dataclasses import dataclass, replace
from datetime import time
from math import ceil, exp, floor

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
    offline_delay: float = 60
    min_before_pause: float = 30
    resume_free: float = 120
    min_pause: float = 600
    # A pause this soon after the last one ended lasts twice as long as that one.
    pause_repeat_window: float = 7200
    max_pause: float = 3600
    has_surplus: bool = False
    surplus_phases: int = 3
    surplus_average: float = 120
    surplus_delay: float = 300
    # From then on an unchanged power reading counts for the present limit too.
    surplus_power_wait: float = 300
    # Above the phase limit: amps per raise, and how old the readings may be.
    headroom_step: int = 2
    headroom_age: float = 180
    # Minimum gap between two overload reductions, used by the regulation step.
    reduce_guard: float = 20


@dataclass(frozen=True)
class Readings:
    """One snapshot of the inputs; None means the value is not available."""

    now: float
    currents: tuple[float | None, ...]
    currents_at: float | None = None  # when the oldest of them was reported
    voltages: tuple[float | None, ...] = ()
    limit: float | None = None  # charger limit as the charger reports it
    power_w: float | None = None
    power_at: float | None = None  # when power_w last updated
    connected: bool = True
    charging: bool = False
    # The charger cannot be reached; connected and charging are then the last known.
    offline: bool = False
    allowed: bool | None = None  # pause switch: True = charging allowed
    soc: float | None = None
    soc_estimate: float | None = None
    car_charging: bool | None = None
    enabled: bool = True  # "Dynamic limit" switch
    to_target: bool = True  # "Charge to target" switch
    target_soc: float = 80
    grid_w: float | None = None  # net import; negative while exporting
    surplus: bool = False  # "Solar surplus charging" switch
    grid_assist_w: float = 0  # what the grid may add to reach the minimum


@dataclass(frozen=True)
class Memory:
    """What the regulator remembers between two steps; times as Readings.now."""

    over_since: float | None = None
    no_data_since: float | None = None
    no_data: bool = False
    offline_since: float | None = None
    offline: bool = False  # the charger has been out of reach for a while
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
    paused_surplus: bool = False
    # The last overload or surplus pause; one that turns into the other is one.
    pause_started_at: float | None = None
    pause_ended_at: float | None = None
    pause_length: float | None = None  # its minimum
    surplus_w: float | None = None  # average of what the car could get
    surplus_at: float | None = None  # last sample in that average
    enough_since: float | None = None  # surplus reaches the charger's minimum
    short_since: float | None = None  # surplus does not reach it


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
    surplus_w: float | None = None
    surplus_needed_w: float | None = None  # what the charger's minimum takes
    restart_at: float | None = None  # the earliest end of the pause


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


def house_load(settings: Settings, r: Readings, headroom: bool = False) -> float | None:
    """Return the highest per-phase current used by everything but the charger.

    With headroom it can be negative: solar power then covers a part of what the
    charger draws, and that part does not load the house connection.
    """
    if not r.currents:
        return None
    loads = []
    for phase, current in enumerate(r.currents):
        if current is None:
            return None
        load = current - _charger_share(settings, r, phase)
        loads.append(load if headroom else max(load, 0))
    return max(loads)


def phase_split(
    settings: Settings, r: Readings
) -> tuple[tuple[float | None, float | None, float | None], ...]:
    """Return (current, house load, charger share) for each phase.

    The share is the one the target current is computed with, but never more
    than the phase current. A phase without a reading has no split, and neither
    has any while the charger cannot be reached, as its draw is not known then.
    """
    split: list[tuple[float | None, float | None, float | None]] = []
    for phase, current in enumerate(r.currents):
        if current is None:
            split.append((None, None, None))
            continue
        if r.offline:
            split.append((current, None, None))
            continue
        share = max(_charger_share(settings, r, phase), 0)
        charger = min(share, max(current, 0))
        split.append((current, current - charger, charger))
    return tuple(split)


def target_current(
    settings: Settings, r: Readings, headroom: bool = False
) -> int | None:
    """Return the charger limit that fits beside the house load."""
    load = house_load(settings, r, headroom)
    if load is None:
        return None
    # Rounded so that float noise cannot cost an amp when rounding down.
    free = floor(round(settings.phase_limit - load, 6))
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
    if surplus_active(settings, r) and r.grid_w is None:
        return True
    # A charger out of reach has a state of its own.
    return settings.has_power and r.charging and r.power_w is None and not r.offline


def surplus_active(settings: Settings, r: Readings) -> bool:
    """Return whether charging has to follow the solar surplus."""
    return settings.has_surplus and r.surplus and r.enabled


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

    offline_since = None
    if r.offline:
        offline_since = r.now if m.offline_since is None else m.offline_since
    # Once noted it lasts, also over a restart, until the charger is back.
    offline = r.offline and (
        m.offline or r.now - offline_since >= settings.offline_delay
    )

    # A target from incomplete readings must not count as stable.
    missing = missing or r.offline
    wanted = None if missing else target_current(settings, r, _headroom(settings, r, m))
    wanted_since = m.wanted_since if wanted == m.wanted else r.now

    return replace(
        m,
        over_since=over_since,
        no_data_since=no_data_since,
        no_data=no_data,
        offline_since=offline_since,
        offline=offline,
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


def _headroom(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether solar power may be taken to carry a part of the charger.

    Only if the charger's draw is measured and all readings are recent: phase
    currents from before a raise beside the power after it, or a car that draws
    less than an assumed current, look the same as solar power.
    """
    if not (settings.has_power and r.charging) or r.power_w is None:
        return False
    if r.power_at is None or r.currents_at is None:
        return False
    oldest = min(r.power_at, r.currents_at)
    return (
        r.now - oldest <= settings.headroom_age
        and (m.confirmed_at is None or r.currents_at > m.confirmed_at)
        and _power_is_fresh(settings, r, m)
    )


def _watts_per_amp(settings: Settings, r: Readings) -> float:
    """Return the power of one amp on every phase the car charges on."""
    phases = range(max(len(r.currents), 1))
    voltage = sum(_voltage(r, phase) for phase in phases) / len(phases)
    return voltage * settings.surplus_phases


def _track_surplus(settings: Settings, r: Readings, m: Memory) -> Memory:
    """Update the average surplus and since when it is enough or not.

    This also runs without a car, so that a new one can be judged at once.
    """
    # Out of reach the charger may report nothing drawn while the car still charges.
    if not settings.has_surplus or r.grid_w is None or r.offline:
        return replace(m, enough_since=None, short_since=None)

    # A stopped charger may still report the power of the finished session.
    power = r.power_w if r.charging else 0
    # A sensor that reports changes only stays silent if the car draws the same
    # after a new limit; waiting for it for ever would hide a loss of the sun.
    waited = m.set_at is not None and r.now - m.set_at >= settings.surplus_power_wait
    if power is not None and (waited or _power_is_fresh(settings, r, m)):
        average = power - r.grid_w
        if m.surplus_w is not None and m.surplus_at is not None:
            weight = exp(-max(r.now - m.surplus_at, 0) / settings.surplus_average)
            average += (m.surplus_w - average) * weight
        m = replace(m, surplus_w=average, surplus_at=r.now)
    if m.surplus_w is None:
        return replace(m, enough_since=None, short_since=None)

    needed = settings.charger_min * _watts_per_amp(settings, r)
    # Half a watt keeps float noise and the average's long tail out of it.
    if m.surplus_w + r.grid_assist_w >= needed - 0.5:
        since = r.now if m.enough_since is None else m.enough_since
        return replace(m, enough_since=since, short_since=None)
    since = r.now if m.short_since is None else m.short_since
    return replace(m, enough_since=None, short_since=since)


def _surplus_limit(settings: Settings, r: Readings, m: Memory) -> int | None:
    """Return the limit that uses the surplus alone, None if it does not count.

    The grid's assistance is only for reaching the minimum.
    """
    if not surplus_active(settings, r):
        return None
    if m.surplus_w is None:
        return settings.charger_min
    amps = floor((m.surplus_w + 0.5) / _watts_per_amp(settings, r))
    return min(max(amps, settings.charger_min), settings.charger_max)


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
    surplus = _surplus_limit(settings, r, m)
    return min(m.set_value, m.wanted, m.wanted if surplus is None else surplus)


def _towards_target(settings: Settings, r: Readings, m: Memory) -> int | None:
    """Return the target if the limit may move there now."""
    if m.wanted is None or m.over_since is not None:
        return None
    wanted = m.wanted
    surplus = _surplus_limit(settings, r, m)
    if surplus is not None and surplus <= wanted:
        wanted = surplus  # an average, so it need not prove to be stable
    elif r.now - m.wanted_since < settings.raise_stable:
        return None
    if m.set_at is not None and r.now - m.set_at < settings.raise_min_interval:
        return None
    reported = _reported_limit(r)
    current = m.set_value if reported is None else reported
    if current is None or wanted == current:
        return None
    uses_power = settings.has_power and r.charging
    if reported is None and (uses_power or wanted > current):
        return None
    if not _power_is_fresh(settings, r, m):
        return None
    if wanted > settings.phase_limit:
        if min(r.power_at, r.currents_at) <= m.wanted_since:
            # The picture changed since; it may be the car and not the sun.
            return None
        # In small steps, as a cloud can take this room away at any time.
        base = max(current, floor(settings.phase_limit))
        wanted = min(wanted, base + settings.headroom_step)
    return wanted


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
    if (
        settings.has_surplus
        and r.grid_w is not None
        and r.grid_w <= -settings.charger_min * _watts_per_amp(settings, r)
        and min(r.currents) >= 0
    ):
        # Export without a negative current: this meter shows no direction, so
        # what looks like a load is solar power that the car can take.
        return True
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
    return replace(
        m,
        paused_overload=False,
        paused_target=False,
        paused_surplus=False,
        pause_request=None,
        # Someone wants to charge now; the surplus has to prove short once more.
        short_since=None if m.paused_surplus else m.short_since,
    )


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


def _room_lasts(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether the phases have had room for long enough to resume."""
    return m.free_since is not None and r.now - m.free_since >= settings.resume_free


def _restart_at(settings: Settings, m: Memory) -> float | None:
    """Return when the minimum length of the pause is over."""
    if m.pause_started_at is None:
        return None
    length = settings.min_pause if m.pause_length is None else m.pause_length
    return m.pause_started_at + length


def _pause_is_over(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether the pause has lasted its minimum length."""
    restart_at = _restart_at(settings, m)
    return restart_at is None or r.now >= restart_at


def _track_pause_length(
    settings: Settings, r: Readings, before: Memory, m: Memory
) -> Memory:
    """Note a pause that started or ended, and how long a new one has to last.

    The car's own charger does not like being switched off and on, so a pause
    that comes soon after another one lasts twice as long.
    """
    was_held = before.paused_overload or before.paused_surplus
    held = m.paused_overload or m.paused_surplus
    if not r.connected:
        return replace(m, pause_started_at=None, pause_ended_at=None, pause_length=None)
    if was_held and not held:
        return replace(m, pause_ended_at=r.now)
    if held and not was_held:
        length = settings.min_pause
        repeated = (
            m.pause_ended_at is not None
            and r.now - m.pause_ended_at < settings.pause_repeat_window
        )
        if repeated and m.pause_length is not None:
            length = max(length, min(2 * m.pause_length, settings.max_pause))
        return replace(m, pause_started_at=r.now, pause_length=length)
    return m


def _surplus_pause(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether the charger has to be paused for want of solar power."""
    if not surplus_active(settings, r):
        return False
    if m.paused_surplus:
        return not (
            m.enough_since is not None
            and r.now - m.enough_since >= settings.surplus_delay
            and _room_lasts(settings, r, m)
            and _pause_is_over(settings, r, m)
        )
    # A pause for another reason goes over into this one without a restart.
    held = m.paused_overload or m.paused_target
    return (
        (r.charging or held)
        and m.short_since is not None
        and r.now - m.short_since >= settings.surplus_delay
    )


def _overload_pause(settings: Settings, r: Readings, m: Memory) -> bool:
    """Return whether the charger has to be paused for an overload."""
    if m.paused_overload:
        return not (_room_lasts(settings, r, m) and _pause_is_over(settings, r, m))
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
    settings: Settings, r: Readings, before: Memory
) -> tuple[bool | None, list[str], Memory]:
    """Return the pause command to send, the events and the new memory."""
    pause, events, m = _decide_pause(settings, r, before)
    return pause, events, _track_pause_length(settings, r, before, m)


def _decide_pause(
    settings: Settings, r: Readings, m: Memory
) -> tuple[bool | None, list[str], Memory]:
    """Return the pause command to send, the events and the new flags."""
    m = _track_pause_times(settings, r, m)
    if r.offline:
        # Nothing the switch shows or is told counts until the charger is back.
        return None, [], replace(m, allowed_at=None)
    if not settings.has_pause:
        m = replace(m, paused_overload=False, paused_target=False, pause_request=None)
        return None, [], replace(m, paused_surplus=False, allowed_at=None)

    m = _track_pause_switch(settings, r, m)
    m = _track_resume(settings, r, m)
    was_paused = m.paused_overload or m.paused_target or m.paused_surplus
    if r.allowed is False and not was_paused and m.pause_request is None:
        return None, [], m  # paused by someone else

    events = []
    for_overload = r.connected and _overload_pause(settings, r, m)
    for_surplus = r.connected and _surplus_pause(settings, r, m)
    if for_overload != m.paused_overload:
        if r.connected:
            events.append("overload_paused" if for_overload else "overload_resumed")
        paused_at = r.now if for_overload else None
        m = replace(m, paused_overload=for_overload, paused_overload_at=paused_at)
    for_target = r.connected and _target_pause(r, m)
    if for_target and not m.paused_target:
        events.append("target_reached")
    if for_surplus != m.paused_surplus and r.connected:
        events.append("surplus_paused" if for_surplus else "surplus_resumed")
    m = replace(m, paused_target=for_target, paused_surplus=for_surplus)

    pause = for_overload or for_target or for_surplus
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
    had_no_data, was_offline = m.no_data, m.offline
    m = _track_time(settings, r, m)
    events = []
    if m.no_data != had_no_data:
        events.append("no_data" if m.no_data else "data_restored")
    if m.offline != was_offline:
        events.append("charger_offline" if m.offline else "charger_online")

    by_hand = _changed_by_hand(r, m)
    # Without a car too, so that the next one starts from the minimum.
    # Out of reach too: a cloud may pass the minimum on once the charger is back.
    hold_minimum = not r.enabled or m.no_data or m.offline or not r.connected
    if by_hand and not hold_minimum:
        m = replace(m, set_value=_reported_limit(r), set_at=r.now, confirmed_at=r.now)
    if r.limit is not None:
        m = replace(m, seen_limit=r.limit)
    m = _track_confirmation(r, m)
    m = _track_surplus(settings, r, m)

    overload = _excess(settings, r) > 0
    lasting = overload and r.now - m.over_since >= settings.overload_delay
    unapplied = _unapplied(r, m)
    # A charger out of reach cannot be expected to answer.
    # What was sent meanwhile may be lost, so it is sent again on return.
    returned = was_offline and not m.offline
    timed_out = (
        unapplied
        and not r.offline
        and (returned or r.now - m.set_at >= settings.readback_timeout)
    )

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
        if timed_out and not by_hand and not returned:
            events.append("limit_not_applied")
        m = replace(m, set_value=value, set_at=r.now, confirmed_at=None)

    pause, pause_events, m = _update_pause(settings, r, m)
    events.extend(pause_events)

    set_to_target, m = _update_target_reset(r, m)
    if set_to_target:
        events.append("target_reset")

    if m.offline:
        status = "charger_offline"
    elif not r.enabled:
        status = "off"
    elif not r.connected:
        status = "waiting"
    elif m.no_data:
        status = "no_data"
    elif lasting:
        status = "reducing"
    else:
        status = "monitoring"
    # A surplus pause goes on without data; "no_data" would read as charging.
    if status != "charger_offline" and (status != "no_data" or m.paused_surplus):
        if m.paused_overload:
            status = "paused_overload"
        elif m.paused_target:
            status = "paused_target"
        elif m.paused_surplus:
            status = "paused_surplus"

    target = target_current(settings, r, _headroom(settings, r, m))
    surplus = _surplus_limit(settings, r, m)
    if target is not None and surplus is not None:
        target = min(target, surplus)
    restart_at = _restart_at(settings, m)
    held = m.paused_overload or m.paused_surplus
    if not held or restart_at is None or restart_at <= r.now:
        restart_at = None

    decision = Decision(
        set_limit=value,
        pause=pause,
        set_to_target=set_to_target,
        status=status,
        target=target,
        overload=overload,
        events=tuple(events),
        surplus_w=(
            m.surplus_w if settings.has_surplus and r.grid_w is not None else None
        ),
        surplus_needed_w=(
            settings.charger_min * _watts_per_amp(settings, r)
            if settings.has_surplus
            else None
        ),
        restart_at=restart_at,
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
