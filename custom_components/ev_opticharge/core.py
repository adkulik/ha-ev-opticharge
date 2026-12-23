"""Control core of EV OptiCharge: plain Python, no Home Assistant imports."""

from dataclasses import dataclass
from math import floor

DEFAULT_VOLTAGE = 230.0
# Below this a voltage reading is not a plausible mains voltage.
MIN_PLAUSIBLE_VOLTAGE = 100.0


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


def target_current(settings: Settings, r: Readings) -> int | None:
    """Return the charger limit that fits beside the house load."""
    load = house_load(settings, r)
    if load is None:
        return None
    free = floor(settings.phase_limit - load)
    return min(max(free, settings.charger_min), settings.charger_max)
