# EV OptiCharge Dashboard Card Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a dashboard card with the integration that shows status and per-phase load (house and charger) and changes every day-to-day setting.

**Architecture:** The integration publishes its own view of the load as unrecorded attributes of the Status sensor. One plain JavaScript file, served and registered by the integration, renders a custom element from those attributes and from the integration's nine entities, found through the frontend entity registry. Pure functions in that file carry the geometry and wording and are tested with Node.

**Tech Stack:** Python 3.14, Home Assistant 2026.10 test package, pytest; plain ES2022 JavaScript (no build, no dependencies), Node's built-in test runner.

**Spec:** `docs/superpowers/specs/2026-12-24-ev-opticharge-card-design.md` (visual reference linked there; the artboard source is saved under `docs/superpowers/specs/card-reference/Main.dc.html` by Task 3)

## Global Constraints

- `core.py` behaviour does not change; additions to it are pure functions with no Home Assistant imports and no clock calls. The existing 339 tests pass unchanged.
- The card shows the integration's numbers; it never recomputes the house or charger share.
- One JavaScript file: `custom_components/ev_opticharge/frontend/ev-opticharge-card.js`. No imports, no build step, no runtime dependencies. Only the documented custom-card interface: `setConfig`, `set hass`, `getCardSize`, `getGridOptions`, `getConfigForm`, `getStubConfig`, `window.customCards`.
- Custom element name `ev-opticharge-card`; card type `custom:ev-opticharge-card`; config key `device_id` (optional).
- Status attribute names exactly: `phases` (list of `{"current","house","charger"}`), `phase_limit`, `charger_min`, `charger_max`, `limit`, `soc`, `connected`, `charging`, `has_pause`, `has_target`, `version`. Amperes are rounded to one decimal; unknown values are `None`.
- Limit line at 80 % of the rail width; rail totals clamped at 125 % of the limit; touch targets at least 44 px.
- Status colour groups: `monitoring`, `paused_target` → ok; `reducing`, `waiting` → warn; `paused_overload`, `no_data` → bad; `off` → off.
- Languages: English and Hungarian inside the card file, English fallback.
- A failure to register the card must not stop entry setup.
- No vendor, device or person names from any specific home in code, tests or texts.
- Commits as `Adam Kulik <55915926+adkulik@users.noreply.github.com>`, no co-author trailers, no session links.
- Version becomes `0.2.0` in `manifest.json` in the last task only.

## Review Focus

1. Status sensor attributes when a reading is missing or not a number → that field is `None`, the list still has one item per configured phase, nothing raises.
2. The card on a dashboard where the integration is older or mid-restart (no `phases` attribute, entities `unavailable` or absent) → renders without rails and with disabled controls, never throws out of `set hass`.
3. Two config entries → the static path and the module URL are registered once; the card with no `device_id` asks to choose a device.
4. A service call from the card that fails or is not reflected in state → the control returns to the entity's state within 5 s.
5. A phase total far above the limit (for example 40 A on 16 A) → the rail fills to its end and no further; widths never exceed 100 % in total.

---

## File Structure

| File | Responsibility |
| --- | --- |
| `custom_components/ev_opticharge/core.py` | adds `phase_split()` |
| `custom_components/ev_opticharge/controller.py` | keeps `view`, the last published picture |
| `custom_components/ev_opticharge/sensor.py` | Status sensor attributes, unrecorded |
| `custom_components/ev_opticharge/frontend.py` | serve and register the card file once |
| `custom_components/ev_opticharge/frontend/ev-opticharge-card.js` | the card: pure functions, element, editor config, strings |
| `tests/test_core_split.py`, `tests/test_status_attributes.py`, `tests/test_frontend.py` | Python tests |
| `tests/js/card.test.mjs` | Node tests of the pure functions |
| `.github/workflows/validate.yml`, `README.md`, `manifest.json` | CI job, documentation, version |

---

### Task 1: The integration publishes its view

**Files:** Modify `core.py`, `controller.py`, `sensor.py`. Create `tests/test_core_split.py`, `tests/test_status_attributes.py`.

**Interfaces — Produces:**
- `core.phase_split(settings: Settings, r: Readings) -> tuple[tuple[float | None, float | None, float | None], ...]` — one `(current, house, charger)` per entry of `r.currents`; `charger` is `_charger_share` capped at `current`, `house = current - charger`; a `None` current gives `(None, None, None)`.
- `Controller.view: dict[str, Any]` — the attribute mapping from Global Constraints, rebuilt in `_update()` from the same `Readings` passed to `step()`; an empty phases list before the first update.
- `Status.extra_state_attributes` returns `controller.view`; `Status._unrecorded_attributes = frozenset({...all eleven names...})`.

- [ ] **Step 1: Failing tests.** `test_core_split.py`: three phases 14/11/16 A, charging, power 6210 W at 230 V → `((14, 5, 9), (11, 2, 9), (16, 7, 9))`; not charging → charger 0 on every phase; share larger than the current → charger equals the current, house 0; one current `None` → `(None, None, None)` for that phase only; one configured phase → one item. `test_status_attributes.py` (through Home Assistant, as `tests/test_controller.py` does): after one tick the Status state has `phases` with three items matching the meter states, `phase_limit` 16, `charger_min` 6, `charger_max` 16, `limit` from the number entity, `soc` the higher of two readings, `has_pause`/`has_target` true, `version` equal to the manifest version; with one current sensor `unknown` that item is all `None`; with no pause switch `has_pause` and `has_target` are false; with a pause switch and no state-of-charge sensor `has_target` is false; the recorder does not keep the attributes (assert `Status._unrecorded_attributes` contains all eleven names).
- [ ] **Step 2:** Run `pytest tests/test_core_split.py tests/test_status_attributes.py -q`, expect failures for the missing function and attributes.
- [ ] **Step 3:** Implement. `version` is read once from the integration's manifest via `homeassistant.loader.async_get_integration`.
- [ ] **Step 4:** Run the full suite and ruff, expect all passing.
- [ ] **Step 5:** Commit "Publish the load picture on the status sensor".

### Task 2: Serve and register the card

**Files:** Create `frontend.py`, `frontend/ev-opticharge-card.js` (a placeholder that only defines an empty custom element and its `window.customCards` entry), `tests/test_frontend.py`. Modify `__init__.py`, `manifest.json` (`"dependencies": ["frontend", "http"]`).

**Interfaces — Produces:** `frontend.async_register_card(hass: HomeAssistant) -> None`, idempotent per Home Assistant run (flag in `hass.data[DOMAIN]`); URL `/ev_opticharge/ev-opticharge-card.js?v=<version>`; called from `async_setup_entry` before the controller starts, wrapped so that any exception is logged once as a warning and setup continues.

- [ ] **Step 1: Failing tests:** after setting up one entry, `GET /ev_opticharge/ev-opticharge-card.js` (with `hass_client`) returns 200 and JavaScript; the URL with the version is in the frontend's extra module URLs; setting up a second entry does not register again (patch `add_extra_js_url` and count calls); when registration raises, the entry is still `LOADED` and a warning is logged.
- [ ] **Step 2–4:** fail, implement with `hass.http.async_register_static_paths([StaticPathConfig(...)])` and `homeassistant.components.frontend.add_extra_js_url`, pass. hassfest must accept the manifest (check the key order hassfest requires: `domain`, `name`, then alphabetical).
- [ ] **Step 5:** Commit "Serve the dashboard card with the integration".

### Task 3: The card's pure functions

**Files:** Modify `frontend/ev-opticharge-card.js`. Create `tests/js/card.test.mjs`, `docs/superpowers/specs/card-reference/Main.dc.html` (copy of the approved artboard source, provided in the task dispatch). Modify `.github/workflows/validate.yml` (add a job running `node --test tests/js/`).

**Interfaces — Produces** (plain functions at module scope, also reachable by the Node tests — the builder chooses how, without breaking loading as a browser module):
- `railGeometry(phase, phaseLimit) -> {housePct, chargerPct, total, over} | null` — percentages of the rail width with the limit at 80 %, sum clamped to 100, `over` when `total > phaseLimit`, `null` when the phase has no current.
- `statusTone(status) -> "ok" | "warn" | "bad" | "off"`.
- `sentence(view, entities, t) -> string` where `view` is the Status attributes plus `status`, `entities` carries `target` and the three switch states, `t` is the string table.
- `strings(language) -> table`, `STRINGS.en`, `STRINGS.hu`.

- [ ] **Step 1: Failing tests** in `tests/js/card.test.mjs`: house 5 + charger 9 on limit 16 → `housePct` 25, `chargerPct` 45, not over; 11 + 9 on 16 → over, sum 100; 40 A on 16 → sum 100 (Review Focus 5); `current: null` → `null`; every status maps to its tone and an unknown status maps to `off`; sentences for each of the seven statuses in English, including charging with and without a target, not connected, and missing `soc` (no "unknown", "null" or "NaN" in any sentence); `strings("hu-HU")` gives Hungarian, `strings("de")` gives English; every key of `STRINGS.en` exists in `STRINGS.hu`.
- [ ] **Step 2–4:** fail (`node --test tests/js/`), implement, pass.
- [ ] **Step 5:** Commit "Add the card's geometry and wording".

### Task 4: The card element

**Files:** Modify `frontend/ev-opticharge-card.js`, `tests/js/card.test.mjs`.

**Interfaces — Consumes:** Task 1's attributes, Task 3's functions. **Produces:** custom element `ev-opticharge-card` with the documented interface; `findEntities(hass, deviceId) -> {status, target_current, overload, dynamic_limit, charge_to_target, charge_target, use_window, window_start, window_end}` (entity ids or `undefined`) resolved from `hass.entities` by `platform === "ev_opticharge"`, `device_id`, and translation key; `pickDevice(hass, deviceId) -> {deviceId} | {error: "none" | "several"}`.

- [ ] **Step 1: Failing tests** (Node, with plain objects standing in for `hass`): `findEntities` finds all nine by translation key regardless of entity id and ignores other platforms and devices; `pickDevice` with one device and no config returns it, with two returns `several`, with none returns `none`; `shouldUpdate(oldHass, newHass, entityIds)` is true only when one of the card's entity states changed.
- [ ] **Step 2–4:** fail, implement the element following the approved artboard (`docs/superpowers/specs/card-reference/Main.dc.html`) and the spec's "What the card shows", "Controls", "Look" and "Delivery" sections: shadow root; neutrals from theme variables, data colours in a light and a dark set switched by `hass.themes.darkMode`; header, sentence, rails, legend, three chips, "Settings" disclosure (closed by default, state kept in `localStorage` inside try/catch), target slider (`number.set_value` on release), two time fields (`time.set_value`), window hint; pending value for at most 5 s (Review Focus 4); disabled controls for unavailable entities; without `phases` no rails and a one-line hint (Review Focus 2); `getConfigForm` with a device selector `{integration: "ev_opticharge"}`; `getStubConfig`; `getCardSize`; `getGridOptions`; nothing thrown out of `set hass` or `setConfig` except the documented configuration error.
- [ ] **Step 5:** Commit "Add the dashboard card".

### Task 5: Documentation and release metadata

**Files:** Modify `README.md`, `manifest.json` (`"version": "0.2.0"`), `tests/` where the version is asserted.

- [ ] **Step 1:** README section "Dashboard card": what it shows, how to add it (card picker, or YAML `type: custom:ev-opticharge-card`, optional `device_id`), that it comes with the integration and needs a browser refresh after an update, that the Status sensor's attributes feed it, and a placeholder line for a screenshot the owner adds after the manual check.
- [ ] **Step 2:** Run the full Python suite, `node --test tests/js/`, ruff; expect all passing.
- [ ] **Step 3:** Commit "Document the dashboard card and bump to 0.2.0".
