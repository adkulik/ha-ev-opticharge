# EV OptiCharge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Home Assistant custom integration that keeps EV charging under a per-phase current limit and stops at a state-of-charge target, configured purely by picking entities.

**Architecture:** A pure control core (`core.py`, no Home Assistant imports) maps one snapshot of readings plus remembered state to one decision. A controller in the Home Assistant layer builds the snapshot from entity states every 10 seconds and on input changes, applies the decision through service calls, persists the memory and fires events. Entities only show and set controller values.

**Tech Stack:** Python 3.14, Home Assistant 2026.12, pytest, pytest-homeassistant-custom-component, ruff.

**Spec:** `docs/superpowers/specs/2026-12-24-ev-opticharge-design.md`

## Global Constraints

- Domain `ev_opticharge`, display name "EV OptiCharge", repository `adkulik/ha-ev-opticharge`.
- No vendor, device or person names from any specific home in code, tests or docs.
- On missing data or doubt the charger goes to its minimum; the limit is never raised on stale data.
- Missing state of charge never pauses charging.
- `core.py` imports nothing from `homeassistant`.
- Timings (seconds): overload delay 15, raise stable 60, raise minimum interval 120, read-back timeout 120, no-data delay 60, at-minimum before pause 30, free room before resume 120, minimum pause 180, control tick 10.
- Defaults: phase limit 16 A, voltage 230 V, charge target 80 %.
- English README; `en` and `hu` translations.
- Commits carry no session links.

## Review Focus

1. A reading that is `unknown`, `unavailable` or not a number: treated as missing, never as 0.
2. The user changes the charger limit by hand while regulation is on: the controller adopts the new value as the current limit and does not fight within the minimum interval.
3. Home Assistant restarts while a pause is active: the pause reason survives and is resumed by the same rules.
4. One-phase installation: one current sensor configured, charger share is the full charger current.
5. Unsigned phase current while solar is exporting: regulation stays on the safe side (may charge slower, never above the limit).

---

## File Structure

| File | Responsibility |
| --- | --- |
| `custom_components/ev_opticharge/core.py` | Settings, Readings, Memory, Decision, `step()`, `window_step()` |
| `custom_components/ev_opticharge/const.py` | Domain, option keys, defaults |
| `custom_components/ev_opticharge/config_flow.py` | Setup and options flow |
| `custom_components/ev_opticharge/controller.py` | Snapshot building, applying decisions, persistence, events |
| `custom_components/ev_opticharge/__init__.py` | Entry setup and unload |
| `custom_components/ev_opticharge/entity.py` | Base entity and device info |
| `custom_components/ev_opticharge/{switch,number,time,sensor,binary_sensor}.py` | Entities from the spec |
| `custom_components/ev_opticharge/{manifest.json,strings.json,translations/*.json,icons.json}` | Metadata and texts |
| `tests/test_core_*.py` | Table-driven tests of the core |
| `tests/test_config_flow.py`, `tests/test_controller.py` | Home Assistant tests |
| `README.md`, `LICENSE`, `hacs.json`, `.github/workflows/validate.yml` | Publishing |

---

### Task 1: Core data model and target current

**Files:** Create `custom_components/ev_opticharge/core.py`, `tests/test_core_target.py`, `pyproject.toml`, `requirements_test.txt`.

**Interfaces — Produces:**

```python
@dataclass(frozen=True)
class Settings:
    phase_limit: float = 16
    charger_min: int = 6
    charger_max: int = 16
    has_power: bool = False
    has_pause: bool = False
    # timings as in Global Constraints, named overload_delay, raise_stable,
    # raise_min_interval, readback_timeout, no_data_delay, min_before_pause,
    # resume_free, min_pause

@dataclass(frozen=True)
class Readings:
    now: float
    currents: tuple[float | None, ...]
    voltages: tuple[float | None, ...] = ()
    limit: float | None = None          # charger limit as the charger reports it
    power_w: float | None = None
    power_at: float | None = None       # when power_w last updated
    connected: bool = True
    charging: bool = False
    allowed: bool | None = None         # pause switch: True = charging allowed
    soc: float | None = None
    soc_estimate: float | None = None
    car_charging: bool | None = None
    enabled: bool = True                # "Dynamic limit" switch
    to_target: bool = True              # "Charge to target" switch
    target_soc: float = 80

def house_load(settings: Settings, r: Readings) -> float | None
def target_current(settings: Settings, r: Readings) -> int | None
```

- [ ] **Step 1: Failing tests** in `tests/test_core_target.py`, parametrized:
  - three phases 10/4/2 A, not charging → target 6 (16 − 10).
  - phases 16/6/6 A, charging 11 040 W at 230 V with power sensor → house load 0, target 16.
  - phases 3/3/3 → target clamped to `charger_max` 16; phases 14/0/0 → clamped to `charger_min` 6.
  - one phase 20 A, charging 3 680 W, one current sensor → house load 4, target 12.
  - a `None` current → `house_load` and `target_current` return `None`.
  - voltage `None` or below 100 → 230 used.
  - without power sensor, charging at limit 10 with phases 14/2/2 → house load 4 (14 − 10), target 12.
- [ ] **Step 2:** Run `pytest tests/test_core_target.py -q`, expect import failure.
- [ ] **Step 3:** Implement. Charger share per phase is `power_w / phases / voltage` with a power sensor, else `limit` while charging, else 0; house load is the maximum over phases of current minus share, floored at 0; target is `floor(phase_limit − house_load)` clamped to the charger range.
- [ ] **Step 4:** Run, expect pass.
- [ ] **Step 5:** Commit "Add control core: target current".

### Task 2: Regulation over time

**Files:** Modify `core.py`; create `tests/test_core_regulation.py`.

**Interfaces — Produces:**

```python
@dataclass(frozen=True)
class Memory:
    over_since: float | None = None
    no_data_since: float | None = None
    no_data: bool = False
    wanted: int | None = None           # target seen, for stability timing
    wanted_since: float | None = None
    set_value: int | None = None        # last limit this integration sent
    set_at: float | None = None
    at_min_since: float | None = None
    free_since: float | None = None
    paused_overload: bool = False
    paused_overload_at: float | None = None
    paused_target: bool = False

@dataclass(frozen=True)
class Decision:
    set_limit: int | None = None
    pause: bool | None = None           # True pause, False resume
    set_to_target: bool | None = None
    status: str = "off"
    target: int | None = None
    overload: bool = False
    events: tuple[str, ...] = ()

def step(settings: Settings, r: Readings, m: Memory) -> tuple[Decision, Memory]
```

- [ ] **Step 1: Failing tests**, each driving `step` through a list of timed readings with a small helper `run(settings, timeline)`:
  - a phase above the limit for 14 s → no change; at 15 s → `set_limit` lowered by the excess rounded up, status `reducing`, never below `charger_min`.
  - two phases over at once → lowered once, not twice, within 20 s.
  - room appears: no raise before the target was stable 60 s and 120 s passed since the last change; with a power sensor also no raise until `power_at` is later than `set_at`; then `set_limit` equals the target.
  - disabled (`enabled=False`) with limit above minimum → `set_limit` = `charger_min`, status `off`.
  - not connected → no `set_limit`, status `waiting`.
  - a current `None` for 59 s → nothing; at 60 s → `set_limit` = `charger_min`, event `no_data`, status `no_data`; data back → event `data_restored`.
  - read-back: limit sent 12, charger still reports 16 after 120 s → sent again with event `limit_not_applied`.
  - Review Focus 2: charger reports a limit that differs from `set_value` within the read-back window after a user change (no pending send) → memory adopts it, no `set_limit` for 120 s.
  - Review Focus 5: unsigned export, phases 10/10/10 with no charging and `enabled` → target 6, never above the limit.
- [ ] **Step 2:** Run, expect failure. **Step 3:** Implement `step` (regulation part). **Step 4:** Run, expect pass. **Step 5:** Commit "Add regulation timing, read-back and no-data fallback".

### Task 3: Overload pause and charge target

**Files:** Modify `core.py`; create `tests/test_core_pause.py`.

**Interfaces:** Consumes Task 2 types. No new names.

- [ ] **Step 1: Failing tests:**
  - charging at `charger_min` for 30 s with a phase over the limit and `has_pause` → `pause=True`, event `overload_paused`, status `paused_overload`; works with `enabled=False` too.
  - same without `has_pause` → no pause, `overload=True`.
  - resume only when every phase is at or below `phase_limit − charger_min` for 120 s and the pause lasted 180 s → `pause=False`, event `overload_resumed`.
  - unplugging clears `paused_overload` without a resume command.
  - target: `to_target`, car charging, max of `soc` and `soc_estimate` ≥ `target_soc` → `pause=True`, event `target_reached`, status `paused_target`.
  - `car_charging=None` falls back to `charging`; both `soc` values `None` → never pauses.
  - turning `to_target` off resumes a target pause; with an overload pause also active → no resume.
  - `to_target=False` and `soc` ≥ 99.5 → `set_to_target=True`, event `target_reset`; `soc_estimate` alone does not trigger it.
  - a pause not made by this integration (`allowed=False`, both flags false) is never resumed.
- [ ] **Step 2–4** as above. **Step 5:** Commit "Add overload pause and charge target".

### Task 4: Time window

**Files:** Modify `core.py`; create `tests/test_core_window.py`.

**Interfaces — Produces:**

```python
def window_step(
    use_window: bool, start: time, end: time, now: time, previous: time,
    enabled: bool, by_window: bool,
) -> tuple[bool, bool]   # (enabled, by_window)
```

- [ ] **Step 1: Failing tests:** crossing `start` between `previous` and `now` while off → `(True, True)`; crossing `end` with `by_window` → `(False, False)`; crossing `end` after a manual switch-on (`by_window=False`) → stays on; window over midnight (22:00–04:00); `use_window=False` → unchanged.
- [ ] **Step 2–4** as above. **Step 5:** Commit "Add time window".

### Task 5: Config flow

**Files:** Create `const.py`, `config_flow.py`, `manifest.json`, `strings.json`, `translations/en.json`, `tests/conftest.py`, `tests/test_config_flow.py`.

**Interfaces — Produces:** option keys in `const.py`: `CONF_CURRENT_SENSORS`, `CONF_VOLTAGE_SENSORS`, `CONF_LIMIT_ENTITY`, `CONF_PHASE_LIMIT`, `CONF_CHARGER_MIN`, `CONF_CHARGER_MAX`, `CONF_POWER_SENSOR`, `CONF_STATUS_SENSOR`, `CONF_CONNECTED_STATES`, `CONF_CHARGING_STATES`, `CONF_PAUSE_SWITCH`, `CONF_SOC_SENSOR`, `CONF_SOC_ESTIMATE_SENSOR`, `CONF_CAR_STATE_SENSOR`, `CONF_CAR_CHARGING_STATES`. All settings live in entry options; entry data is empty.

- [ ] **Step 1: Failing tests:** user flow with the required fields creates an entry titled "EV OptiCharge"; minimum above maximum → error `min_above_max`; no current sensor → form error; options flow changes `CONF_PHASE_LIMIT` to 15 and reloads; second entry with the same limit entity aborts `already_configured`.
- [ ] **Step 2–4** as above. Flow has two steps: `user` (required fields, with minimum and maximum prefilled from the number entity) and `optional`. **Step 5:** Commit "Add config flow".

### Task 6: Controller and entities

**Files:** Create `controller.py`, `__init__.py`, `entity.py`, `switch.py`, `number.py`, `time.py`, `sensor.py`, `binary_sensor.py`, `icons.json`, `tests/test_controller.py`.

**Interfaces — Consumes:** `step`, `window_step`, option keys. **Produces:** `class Controller` with `async_start()`, `async_stop()`, attributes `decision: Decision`, `enabled`, `to_target`, `target_soc`, `use_window`, `window_start`, `window_end`, and `async_set(**changes)`; entry `runtime_data` is the controller. Event name `ev_opticharge_event` with data `{"type": ..., "entry_id": ...}`.

- [ ] **Step 1: Failing tests** with mock entities:
  - overload on a phase sensor for 15 s (time moved with `async_fire_time_changed`) → `number.set_value` called on the limit entity with the lowered value.
  - Review Focus 1: current sensor state `unknown` for 60 s → limit set to the minimum and an `ev_opticharge_event` of type `no_data` fired.
  - target reached → `switch.turn_off` on the pause switch, sensor "Status" is `paused_target`.
  - Review Focus 3: unload and set up again while `paused_overload` → still paused, resumes by the rules.
  - turning the "Dynamic limit" switch off → limit set to the minimum.
  - entities exist with the unique IDs `<entry_id>_<key>` for keys `dynamic_limit`, `charge_to_target`, `charge_target`, `use_window`, `window_start`, `window_end`, `target_current`, `status`, `overload`.
  - Review Focus 4: one current sensor configured → setup works and regulates.
- [ ] **Step 2–4** as above. A reading is missing when the state is absent, `unknown`, `unavailable` or not a float. Memory and user-set values persist with `helpers.storage.Store` keyed by entry id. **Step 5:** Commit "Add controller and entities".

### Task 7: Publishing

**Files:** Create `README.md`, `LICENSE` (MIT, copyright Adam Kulik), `hacs.json`, `translations/hu.json`, `.github/workflows/validate.yml` (hassfest, HACS action, pytest, ruff).

- [ ] **Step 1:** README: what it does, the safety statement ("does not replace hardware protection; experimental"), installation through the Marketplace as a custom repository, configuration fields, entities, events with an example notification automation, funding links.
- [ ] **Step 2:** Hungarian translation of every key in `strings.json`.
- [ ] **Step 3:** Run `pytest -q` and `ruff check . && ruff format --check .`, expect clean.
- [ ] **Step 4:** Commit "Add README, licence, Hungarian translation and CI".
