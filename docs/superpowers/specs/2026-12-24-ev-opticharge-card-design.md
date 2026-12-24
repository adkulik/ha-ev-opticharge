# EV OptiCharge dashboard card — design

Date: 2026-12-24
Visual reference (approved): https://claude.ai/artifact/2A1B6MqAZMN8TV9z5XdAz3
— three artboards: charging in a light theme, charging in a dark theme, one
phase over its limit.

## Intent

The integration creates nine separate entities. To understand what it is doing
the owner has to read several of them and work out the rest. The card answers
three questions at a glance: how loaded is each phase, how much of that is the
car, and why is the charger's limit where it is. Everything the owner changes
day to day is changed from the same card.

Two audiences: the owner's own dashboard, and anyone who installs the
integration.

## Goals

- One card shows status, per-phase load split into house and charger, the
  charger limit, state of charge and target.
- The card switches "Dynamic limit", "Charge to target" and "Use time window",
  and sets the charge target and the window start and end.
- The card arrives with the integration: no second installation, and the card
  and integration versions always match.
- Adding the card needs one choice at most (which EV OptiCharge device), and
  none when there is only one.
- It follows the dashboard's theme, light or dark, and works in English and
  Hungarian.

## Non-goals

- No history graph; the built-in history card does that.
- The card does not edit the integration's options (which sensors, which
  charger). Those stay in the integration's own options dialog.
- No separate repository and no separate Marketplace entry for the card.
- No build step, no bundler, no runtime dependencies.

## Anti-goals

- A card that shows numbers the integration did not use. The card must show the
  integration's own view of the load, not recompute it from other entities.
- A card that breaks the dashboard when an entity is missing, unavailable, or
  the integration is older than the card expects.
- Writing a large attribute set into the recorder every 10 seconds.

## Approaches considered

1. **Card shipped inside the integration (chosen).** The integration serves one
   JavaScript file and registers it with the frontend. One install, no version
   skew, one repository. Cost: a few lines of setup code in the integration and
   one more thing that can fail at startup.
2. Separate repository installed from the Marketplace as a dashboard plugin.
   The usual form for cards, independently released. Cost: two installs, two
   releases, and a card that can be newer or older than the integration.
3. Two smaller cards (status and settings). More flexible placement, twice the
   work, and against the "everything in one place" aim.

The owner chose 1.

## What the card shows

Top to bottom, as in the visual reference:

1. **Header.** The card title ("EV OptiCharge") and a status pill. The pill
   text is the integration's status in the user's language; its colour group is:
   - following the load (`monitoring`): green
   - `reducing`, `waiting`: amber
   - `paused_overload`, `no_data`: red
   - `paused_target`: green (it is the intended end state)
   - `off`: grey
2. **One sentence** saying what is happening and why, built from status,
   charger limit, state of charge and target. Examples:
   "Charging at 9 A, from 64 % to 80 %." / "L3 is 4 A over the limit, the
   charger drops to 6 A." / "Paused: 80 % reached." / "Paused: overload." /
   "No meter data, the charger is at its minimum." / "Off. The charger stays at
   its minimum (6 A)." / with no car connected: "No car connected."
   Parts whose data is missing are left out of the sentence rather than shown
   as "unknown".
3. **Phase rails.** One horizontal rail per configured phase (1 to 3), labelled
   L1 to L3. Each rail has a solid segment for the house load and a hatched
   segment for the charger's share, then the total in amperes. A vertical line
   marks the per-phase limit at four fifths of the rail's width, so an overshoot
   is visible beyond it. A rail whose total exceeds the limit draws its charger
   segment in the danger colour and its number in the danger colour and medium
   weight. Totals above 125 % of the limit are clamped to the rail's end. A
   small legend names the two segments and the limit ("16 A limit").
4. **Three toggle chips**: "Dynamic limit", "Target: 80 %" (charge to target,
   showing the current target), "Time window". A pressed chip is filled.
5. **"Settings" disclosure**, closed by default, remembering its state per
   browser. Inside: a slider for the charge target (the number entity's own
   min, max and step), two time fields for the window start and end, and one
   line saying what the window currently does.

Parts without data disappear without leaving a gap. The integration can stop
at a target only with a pause switch and at least one state-of-charge sensor;
when either is missing the target chip and the target slider are not shown and
the sentence leaves the state of charge out. (`has_target` among the status
attributes tells the card.)

## Where the numbers come from

The card must not need to know which meter or charger entities the integration
was configured with, and must show what the integration itself computed. So the
integration publishes its view:

- The **Status** sensor gains state attributes, updated on every tick:
  - `phases`: a list, one item per configured phase, each
    `{"current": <A or null>, "house": <A or null>, "charger": <A or null>}`
    where `house + charger = current` when all are known
  - `phase_limit`, `charger_min`, `charger_max` (A)
  - `limit` (the charger's reported limit, A or null)
  - `soc` (the higher of the available state-of-charge readings, % or null)
  - `connected`, `charging` (booleans as the core used them)
  - `has_pause` (whether a pause switch is configured), `has_target` (pause
    switch and at least one state-of-charge sensor configured)
  - `version` (the integration version string)
- All of these are excluded from the recorder (`_unrecorded_attributes`), so
  the database keeps only the status value.
- The split per phase is exactly what the core used for its decision (the
  charger's share from the power reading, or its limit when there is no power
  sensor, and zero when not charging). No second calculation in the card.

The card finds the nine EV OptiCharge entities of the chosen device through the
frontend's entity registry (integration platform plus each entity's translation
key), not by entity ID, so renamed entities keep working.

## Controls

- Chips call `switch.toggle` on the matching switch.
- The slider calls `number.set_value` when released (not while dragging) and
  shows the dragged value meanwhile.
- The time fields call `time.set_value` on change.
- While a call is pending the control shows the new value; if the state has not
  followed within 5 seconds it returns to the entity's state. Failures are not
  swallowed: the standard frontend error toast appears.
- Unavailable entities render their control disabled.

## Delivery

- The file lives at `custom_components/ev_opticharge/frontend/ev-opticharge-card.js`.
- On integration setup (once per Home Assistant run, not once per entry) the
  integration registers a static path for it and adds it as an extra frontend
  module URL with the integration version as a query string, so a new version
  is not served from cache.
- If registration fails, the integration logs one warning and continues: the
  card is optional, charging control is not.
- The card registers itself in the card picker as "EV OptiCharge" with a
  description and a preview.
- Card configuration: one optional key, `device_id`, chosen in the visual
  editor with a device selector limited to this integration. Without it the
  card uses the only EV OptiCharge device, and shows a short message asking to
  choose one when there are several.
- The card reports a sensible size for both the masonry and the sections
  layout (full width of one section column; height that grows when the settings
  are open).

## Look

As in the visual reference. Rules a builder needs:

- Neutral colours (card background, text, dividers, track) come from the
  dashboard theme's variables, so the card belongs to whatever theme is active.
  Data colours are the card's own and have a light and a dark set, switched by
  the theme's dark-mode flag: house slate, charger green with a lighter hatch,
  amber for waiting, red for over-limit, filled chips in the icon's deep teal
  (light) or mint (dark).
- The house and charger segments differ in pattern (solid against hatched),
  not only in colour.
- Home Assistant's own font; numbers use tabular figures.
- Touch targets are at least 44 px high. Chips are real buttons with
  `aria-pressed`; the disclosure is a button with `aria-expanded`; the slider
  and time fields have labels. Text contrast at least 4.5:1 in both sets.
- Motion: only the rail segments' width eases when values change and the
  disclosure chevron turns. No entrance animation. With reduced motion
  requested, nothing eases.
- Narrow cards: chips wrap; the rails keep their three-column grid.

## Languages

English and Hungarian strings are inside the card file, chosen by the
frontend's language, English as the fallback. Status names reuse the
integration's own translated entity states where the frontend provides them.

## Constraints

- One plain JavaScript file, a custom element with a shadow root, no imports,
  no build. It must not depend on frontend internals beyond the documented
  custom-card interface (`setConfig`, `hass` setter, `getCardSize`,
  `getGridOptions`, `getConfigForm`, `getStubConfig`, `window.customCards`).
- The card re-renders only when one of its own entities changed.
- An integration older than the card (no `phases` attribute) shows the card
  without rails and a one-line hint to update the integration, never an error.
- No vendor, device or person names from any specific home in code, tests or
  texts.
- The existing 339 tests keep passing; the core is not changed.

## Tests

- Python: the status sensor carries the attributes above with the values the
  core used (three phases, one phase, missing readings as null); they are not
  recorded; the static path and module URL are registered once with two
  entries; a failing registration does not stop entry setup.
- JavaScript: the pure parts (rail geometry, over-limit rule, clamping, the
  sentence for each status, language fallback) are plain functions testable
  with Node's built-in test runner, run in CI. No browser tests in this version.
- Manual check on a real dashboard in light and dark theme before release.

## Left to the builder

- How the pure functions are exposed to the Node tests from a file that is
  also loaded as a browser module.
- The exact attribute names of the theme variables used for neutrals.
- Whether the status attributes are produced in `core.py`'s `Decision` or
  assembled in the controller from values it already has — as long as they are
  the values the decision used and `core.py`'s behaviour does not change.

## Release

Version 0.2.0 of the integration: card included, README section with a
screenshot and the one-line card configuration.
