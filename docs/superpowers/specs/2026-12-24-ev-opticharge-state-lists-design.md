# Choosing the charger's states — design

Date: 2026-12-24

## Intent

The integration has to be told which values of the charger's status sensor mean
"a car is connected" and which mean "charging". Today these are free-text
lists on a form that does not yet know which sensor was chosen. A new user has
no way to know what to type, and a missing state has an ugly effect: the
integration's own pause reads as unplugging, it resumes the charger, charging
starts, it pauses again, and so on.

Two changes: make the lists something you pick from, filled in by the
integration itself; and stop the pause-resume cycle when a list is still wrong.

## Goals

- Nobody has to type a state they have not seen. The states to choose from are
  shown, and the sensor's present state is named.
- The same for the car's charging-state sensor.
- An incomplete list cannot switch the charger on and off more than a few
  times; the user is told which state is missing.
- Existing entries keep working unchanged, with their saved lists ticked.

## Non-goals

- No guessing which states mean "connected" from their names or language.
- No change to the regulation or pause rules of the control core.
- No change to the dashboard card.

## Anti-goals

- A setup that cannot be completed when the recorder has no history or is not
  loaded.
- A guard that leaves a car paused without telling anyone why.
- Reading large amounts of history on the event loop.

## Approaches considered

**For the lists**

1. **A separate step after the sensors, with pickable states (chosen).** The
   third step only picks entities. If a status sensor was picked, a step for
   its states follows, and likewise for the car's sensor. Cost: up to two more
   steps.
2. Keep one step and validate what was typed against known states. Still
   typing, and no help in knowing what to type.
3. Learn the states silently over the first days. Nothing to configure, but
   the integration would act on guesses about a real charger.

**For the cycle guard**

1. **In the Home Assistant layer, by learning the offending state (chosen).**
   The reader that turns the status text into "connected" notices when one
   particular state keeps appearing right after the integration's own pause
   and from then on treats that state as "connected". The control core is not
   changed.
2. In the control core, by counting unplug events during pauses. The core does
   not know state texts, so it could only distrust "not connected" as a whole,
   which also disables the minimum-while-unplugged rule.
3. No guard, only better lists. Leaves the cycle for anyone whose charger shows
   a state that has not occurred yet.

The owner asked for both parts in one release.

## The setup and options flow

Steps: `user`/`init` (unchanged) → `charger` (unchanged) → `optional` →
`charger_states` (only with a status sensor) → `car_states` (only with a car
charging-state sensor) → saved.

- `optional` keeps its entity fields and loses the three state lists.
- `charger_states` shows two multi-select fields: states meaning a car is
  connected, and states meaning the charger is charging. Both are required.
  The step's description names the sensor and its present state ("The sensor
  shows: Paused"), or says that it has no state right now.
- `car_states` shows one multi-select field: states meaning the car is
  charging. Required.
- The options offered in each field are, without duplicates and in this order:
  the sensor's own `options` attribute if it has one; for a binary sensor
  `on` and `off`; the present state; the distinct states recorded in the last
  14 days; and any state already saved for that field. `unknown` and
  `unavailable` are never offered.
- Every field accepts a typed value that is not in the list.
- In the options flow the saved lists are pre-selected. If the sensor was
  changed in this run of the flow, nothing is pre-selected for it.
- A step is skipped when its sensor is not set, and its saved lists are
  dropped with the sensor.
- The charger-states description carries the warning that the state the
  charger shows while paused belongs to the connected states.
- History is read through the recorder's own executor. Without a recorder, or
  when reading fails, the step is shown with the other sources and one line
  saying that no history was available. At most the 14-day window and a cap on
  rows; the builder chooses the cap.
- Stored option keys and their meaning do not change, so the controller, the
  core and existing entries need no migration.

## The cycle guard

Where: the reader that produces `connected` and `charging` from the status
sensor, and the controller around it. Not the control core.

- The controller tells the reader on each tick whether the integration holds a
  pause (a pause flag is set or a pause request of its own is pending).
- The reader counts a **doubtful unplug** when the status changes from a
  connected state to a state that is not in the connected or charging lists
  while a pause is held. It remembers the state's text and the time.
- When the same state has produced 3 doubtful unplugs within 30 minutes, that
  state is **learned**: from that moment it counts as "connected, not
  charging", exactly as if it were in the connected list. The reading that
  completes the count is already treated this way, so the third unplug does
  not end the pause.
- Learned states are stored with the entry's other stored values, tied to the
  status sensor and the configured connected and charging lists. Changing any
  of those in the options forgets them.
- When a state is learned, the controller fires `ev_opticharge_event` with type
  `states_incomplete` and the state's text in the event data (`state`), and
  raises a Repairs issue: "The charger showed '<state>' right after EV
  OptiCharge paused it, three times. It is now treated as 'car connected'. Add
  it to the connected states in the integration's options to confirm." The
  issue is removed when the options are saved with that state in the connected
  list, when the learned states are forgotten, or when the entry is removed.
- `unknown` and `unavailable` are never counted or learned.
- Effect on the two pauses: a target pause stays in place (its reason holds);
  an overload pause ends by the existing free-room rule. A real unplug shows a
  different state and is handled as today.

## Constraints

- `core.py` is not changed.
- No vendor, device or person names from any specific home in code, tests or
  texts.
- English and Hungarian texts for every new step, field, error, event name in
  the README, and the Repairs issue.
- The existing tests keep passing, except the flow tests that typed the state
  lists into the `optional` step; those move to the new steps.

## Tests

- Flow: states offered from the `options` attribute; from recorded history;
  the present state; a binary sensor; saved values pre-selected; a typed value
  accepted; empty selection rejected; steps skipped without their sensor and
  saved lists dropped; no recorder → step still shown; sensor changed in the
  options flow → nothing pre-selected.
- Guard, through Home Assistant with time moved: a state missing from the list
  appears after each pause → at most 3 resumes, then the pause holds, one
  `states_incomplete` event with the state, one Repairs issue; a real unplug
  (a different state) still ends the pause; learned states survive a restart;
  changing the connected list forgets them and removes the issue; a doubtful
  unplug older than 30 minutes does not count; `unavailable` never counts.

## Left to the builder

- The selector used for the multi-select with typed values, and how the
  present state is put into the step description.
- The row cap for the history read and how distinct states are collected.
- Where the learned states live in the stored data.

## Release

Version 0.3.0. README: the configuration section describes the new steps, the
events table gains `states_incomplete`, and "Things to get right" explains the
guard.
