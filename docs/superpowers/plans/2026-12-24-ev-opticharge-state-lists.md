# Choosing the Charger's States Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the user pick the charger's and the car's states from a list the integration fills in, and stop the pause-resume cycle when a list is still incomplete.

**Architecture:** A helper collects the states a sensor can show (its `options`, its present state, the recorder's last 14 days, saved values). The flow gains two steps that use it. The reader that turns the status text into "connected" learns a state that keeps appearing right after the integration's own pause; the controller stores what was learned, fires an event and raises a Repairs issue. The control core is not touched.

**Tech Stack:** Python 3.14, Home Assistant 2026.10 test package, pytest. Home Assistant's recorder history API, select selector, issue registry.

**Spec:** `docs/superpowers/specs/2026-12-24-ev-opticharge-state-lists-design.md`

## Global Constraints

- `custom_components/ev_opticharge/core.py` is not changed.
- Option keys and their meaning do not change: `CONF_CONNECTED_STATES`, `CONF_CHARGING_STATES`, `CONF_CAR_CHARGING_STATES` stay lists of strings in entry options. No migration, `VERSION` stays 1.
- Flow step ids exactly: `user`/`init`, `charger`, `optional`, `charger_states`, `car_states`.
- History window 14 days. `unknown` and `unavailable` are never offered, counted or learned.
- Guard: 3 doubtful unplugs of the same state within 1800 seconds learn it; the reading that completes the count is already treated as connected.
- New event type `states_incomplete`, with `state` in the event data beside `type` and `entry_id`.
- Repairs issue id `states_incomplete_<entry_id>`, translation key `states_incomplete`, placeholder `state`, severity warning, not fixable.
- Setup must complete without a recorder and when reading history fails.
- English and Hungarian texts for everything new; `translations/en.json` equals `strings.json`.
- No vendor, device or person names from any specific home in code, tests or texts.
- Commits as `Adam Kulik <55915926+adkulik@users.noreply.github.com>`, no co-author trailers, no session links.
- Version becomes `0.3.0` in `manifest.json` in the last task only.

## Review Focus

1. A status sensor whose history holds thousands of rows or numeric-looking states → the step still opens quickly with a bounded list; the event loop is not blocked.
2. An existing entry opened in the options flow and saved without touching anything → its options are unchanged, key for key.
3. The options flow with the status sensor removed → both charger state lists disappear from the options, the step is skipped, and the controller treats the car as it does without a status sensor.
4. A real unplug during a target pause (the usual morning) → handled as today: the pause ends, nothing is learned, no issue.
5. Home Assistant restart between the second and the third doubtful unplug → the count is not lost in a way that lets the cycle run longer than it would without the restart by more than one round.

---

## File Structure

| File | Responsibility |
| --- | --- |
| `custom_components/ev_opticharge/states.py` | collect the states a sensor can show |
| `custom_components/ev_opticharge/config_flow.py` | the two new steps |
| `custom_components/ev_opticharge/readings.py` | count doubtful unplugs, learn states |
| `custom_components/ev_opticharge/controller.py`, `storage.py` | pass "holds a pause", store learned states, event, Repairs issue |
| `custom_components/ev_opticharge/strings.json`, `translations/*.json`, `manifest.json` | texts, `after_dependencies` gains `recorder` |
| `tests/test_states.py`, `tests/test_config_flow.py`, `tests/test_guard.py` | tests |
| `README.md` | documentation |

---

### Task 1: Collect the states a sensor can show

**Files:** Create `states.py`, `tests/test_states.py`. Modify `manifest.json` (`after_dependencies`: `frontend`, `http`, `recorder`).

**Interfaces — Produces:**
- `async def async_known_states(hass: HomeAssistant, entity_id: str, saved: Iterable[str] = ()) -> KnownStates`
- `@dataclass(frozen=True) class KnownStates: states: list[str]; current: str | None; history_read: bool` — `states` in the order: the entity's `options` attribute, `on`/`off` for a `binary_sensor`, the present state, recorded states (most time spent first is not required; first-seen order is fine), then `saved`; no duplicates; never `unknown`, `unavailable` or an empty string. `current` is the present state or `None` when absent, unknown or unavailable. `history_read` is false without a recorder or when reading raised.
- Constants `HISTORY_DAYS = 14`, `MAX_HISTORY_ROWS` (builder's choice, at most 5000), `MAX_STATES = 50` (a longer result is cut after the first 50).

- [ ] **Step 1: Failing tests** in `tests/test_states.py` (use the test package's `recorder_mock` fixture for the history cases and wait for the recorder to commit): an enum sensor's `options` come first and in their order; a binary sensor offers `on` and `off`; the present state is included and reported as `current`; states recorded over the last days are included and a state older than 14 days is not; saved values are appended; `unknown`, `unavailable` and `""` never appear; duplicates collapse; without the recorder component `history_read` is false and the other sources still work; when the history call raises (patch it) the result is the same as without a recorder; 80 distinct recorded states give 50.
- [ ] **Step 2:** Run `pytest tests/test_states.py -q`, expect failures for the missing module.
- [ ] **Step 3:** Implement. Read history with the recorder's own executor (`recorder.get_instance(hass).async_add_executor_job`) and `history.state_changes_during_period(..., no_attributes=True, limit=MAX_HISTORY_ROWS)`; check `"recorder" in hass.config.components` first; import the recorder inside the function.
- [ ] **Step 4:** Run the full suite and ruff, expect all passing.
- [ ] **Step 5:** Commit "Collect the states a sensor can show".

### Task 2: The two state steps of the flow

**Files:** Modify `config_flow.py`, `strings.json`, `translations/en.json`, `translations/hu.json`, `tests/test_config_flow.py`.

**Interfaces — Consumes:** `async_known_states`. **Produces:** steps `charger_states` (fields `CONF_CONNECTED_STATES`, `CONF_CHARGING_STATES`) and `car_states` (field `CONF_CAR_CHARGING_STATES`), each a `SelectSelector` with `multiple=True`, `custom_value=True`, list mode; description placeholders `sensor` (the entity's name or id), `current` (the present state, or the translated "nothing right now" text chosen by the builder) and `history_note` (empty, or the one line saying no history was available). Error key for an empty required selection: `states_required` (existing key).

- [ ] **Step 1: Failing tests** (extend `tests/test_config_flow.py`; move the existing tests that typed state lists into `optional` to the new steps): with a status sensor the flow goes `optional` → `charger_states` and the form offers the sensor's `options`; its description placeholders carry the present state; choosing states creates the entry with the same option keys as before; a typed value not in the list is accepted and saved; an empty connected or charging selection gives `states_required` on that field; without a status sensor and without a car sensor the flow ends after `optional` and the options hold none of the three lists; with only a car sensor it goes `optional` → `car_states`; with both it goes `charger_states` → `car_states`; options flow: saved lists are pre-selected (suggested values) and saving unchanged leaves `entry.options` equal to before (Review Focus 2); options flow with the status sensor removed drops both charger lists (Review Focus 3); options flow with the status sensor changed pre-selects nothing; with history unavailable the step is shown and `history_note` is not empty.
- [ ] **Step 2–4:** fail, implement, pass. `OPTIONAL_SCHEMA` loses the three `STATES` fields; `_optional_errors` keeps only the voltage-sensor check; strings for both steps in English and Hungarian, the charger step's description containing the paused-state warning.
- [ ] **Step 5:** Commit "Pick the charger's and the car's states from a list".

### Task 3: Learn a state that follows the integration's own pause

**Files:** Modify `readings.py`, `controller.py`, `storage.py`, `strings.json`, `translations/*.json`. Create `tests/test_guard.py`.

**Interfaces — Produces:**
- `SourceReader.read(now, *, holds_pause: bool, **controls)`; `SourceReader.learned: tuple[str, ...]` (states treated as connected); `SourceReader.newly_learned: str | None` (set by the read that learned a state, `None` otherwise); `SourceReader.restore(learned: Iterable[str], doubts: Mapping[str, Iterable[float]])` and `SourceReader.doubts: dict[str, tuple[float, ...]]` for persistence.
- A doubtful unplug: the previous known status was a connected or charging state (configured or learned), the new known status is neither, and `holds_pause` is true. Times older than 1800 s are dropped when counting.
- `Controller` passes `holds_pause` computed from its memory before the read (a pause flag set or `pause_request is not None`), stores `learned` and `doubts` with the entry's data under keys `learned_states` and `doubtful_unplugs`, together with `CONF_STATUS_SENSOR`, `CONF_CONNECTED_STATES` and `CONF_CHARGING_STATES` as they were when stored; on load they are restored only if those three equal the current options.
- When `newly_learned` is set: fire the event (Global Constraints) and create the Repairs issue. On start, delete the issue when nothing is learned or every learned state is in the configured connected list. `async_remove_entry` deletes the issue.

- [ ] **Step 1: Failing tests** in `tests/test_guard.py`, through Home Assistant with time moved, a status sensor with connected `["connected"]`, charging `["charging"]`, a pause switch and state-of-charge at the target so that charging is paused at once: the charger answers each pause by showing `suspended` (not listed) and each resume by `charging` → over 30 minutes at most 2 resume calls, then the pause holds and the status sensor reads `paused_target`; exactly one event `states_incomplete` with `state == "suspended"`; exactly one Repairs issue with that placeholder; a real unplug (`available`, not listed, once) during a target pause ends the pause as before and learns nothing (Review Focus 4); two doubtful unplugs, then 31 minutes, then a third → nothing learned; `unavailable` after a pause never counts; after learning, unload and set up again → still learned, no new event; after learning, save options with `suspended` added to the connected states → the issue is gone and `learned` is empty; a restart between the second and third doubtful unplug → learned on the third or fourth at the latest (Review Focus 5).
- [ ] **Step 2–4:** fail, implement, pass. The existing controller tests keep passing; where they call `read` directly, add `holds_pause`.
- [ ] **Step 5:** Commit "Stop a pause from being mistaken for unplugging".

### Task 4: Documentation and release metadata

**Files:** Modify `README.md`, `manifest.json` (`"version": "0.3.0"`).

- [ ] **Step 1:** README: the configuration section describes the two state steps (where the offered states come from, that a state can be typed, that the present state is shown); "Things to get right" explains the guard in three sentences and what the Repairs issue asks for; the events table gains `states_incomplete` with its `state` field.
- [ ] **Step 2:** Run the full Python suite, `node --test "tests/js/*.test.mjs"` and ruff; expect all passing.
- [ ] **Step 3:** Commit "Document the state steps and the guard, bump to 0.3.0".
