# EV OptiCharge: design

Status: draft for approval, 2026-12-24.

## Intent

EV OptiCharge is a Home Assistant custom integration that keeps EV charging
inside the limits of a home's grid connection and stops charging at a chosen
state of charge. It works with any charger and any meter that already expose
the needed entities in Home Assistant.

It exists for two reasons:

1. To replace a working but hand-built set of helpers and automations (one
   template sensor, five automations, four helper toggles) on the author's
   own system with one tested component.
2. To be publishable, so other people with the same problem can use it.

## Goals

- Never let a phase stay above the configured limit while the charger can
  still be turned down or paused.
- Behave safely when data is missing or the charger does not respond.
- Need no charger- or meter-specific code: everything is configured by
  picking entities.
- Do everything the current setup does, so the old automations can be
  switched off.
- Keep the control logic testable without hardware.

## Non-goals (first version)

- Solar surplus charging.
- More than one charger per meter.
- Talking to chargers, meters or cars directly. Their own integrations do
  that.
- Sending notifications to a specific phone. The integration fires events;
  the user wires notifications.

## Anti-goals

- A regulator that fails open: on missing data or doubt it must fall back to
  the charger's minimum, never raise the current.
- A charge target that leaves the car uncharged because a sensor went
  stale: on missing state of charge, charging continues.
- Device names or vendor specifics from the author's home in the code.

## Constraints learned from the existing setup

- Phase currents from a DSMR P1 meter are whole amps and unsigned.
- The charger is controlled through a cloud integration. A changed limit can
  take about 90 seconds to be confirmed, and the charger's power reading
  updates about every 90 seconds.
- The charger accepts 6 to 16 A. Below the minimum the only option is to
  pause.
- State of charge from the car can stay unchanged for hours while charging;
  a second, estimated sensor fills the gap.

## Approaches considered

1. **Automation blueprint.** Fast to publish, but the logic lives in
   templates that cannot be unit tested, and several interacting
   automations are hard to reason about. Rejected.
2. **Fork of EVSE Load Balancer.** Per-charger adapter code that cannot be
   tested without each charger, no Wallbox support, known stuck-state bug.
   Rejected; its lessons are kept.
3. **Own integration with a pure control core (chosen).** The decision logic
   is plain Python with no Home Assistant imports: it takes a snapshot of
   readings and its previous state and returns what to do. A thin Home
   Assistant layer reads entities, calls the core and applies the result.
   The core is covered by table-driven tests.

## Configuration (config flow, changeable later in options)

Required:

- Phase current sensors: one to three.
- Charger current limit: a `number` entity.
- Phase limit in amps (default 16).
- Charger minimum and maximum current (default from the number entity).

Optional:

- Phase voltage sensors (default 230 V).
- Charger power sensor. With it the house load is measured as phase current
  minus the charger's share. Without it the charger is assumed to draw its
  current limit on every phase while charging.
- Charger status sensor and the states that mean "car connected" and
  "charging".
- Charger pause switch. Without it the integration cannot pause, and
  reports an overload it cannot resolve.
- State of charge sensor, optional second (estimated) sensor, and an
  optional car charging-state sensor with its "charging" state.

## Entities

- Switch "Dynamic limit": master switch. Off means the charger is held at
  its minimum current.
- Switch "Charge to target": on stops at the target, off charges to full.
- Number "Charge target" (percent, default 80).
- Time "Window start" and "Window end", switch "Use time window".
- Sensor "Target current" (amps).
- Sensor "Status": `off`, `monitoring`, `reducing`, `waiting`,
  `paused_overload`, `paused_target`, `no_data`.
- Binary sensor "Overload".

## Rules

Load regulation:

- House load per phase is the measured current minus the charger's share
  when the charger is charging: from the power reading, or without a power
  sensor the charger's current limit.
- Target current is the phase limit minus the highest house load, clamped
  to the charger's range.
- Down: if any phase is above the limit for 15 seconds, lower the limit at
  once by the measured excess, or to the target if that is lower, at most once
  every 20 seconds.
- Otherwise (up, or down to the target): only when the target has been stable
  for 60 seconds, at least 120 seconds have passed since the last change, the
  last limit is confirmed and, while charging with a power sensor, a power
  reading newer than the confirmation has arrived.
- After every change the limit is read back. If it has not taken effect
  after 120 seconds it is sent again; a raise that there is no longer room
  for is given up, and under a lasting overload the minimum is sent.
- If any required reading is unavailable for 60 seconds: set the charger to
  its minimum and report `no_data`.
- The limit follows the target only while a car is connected. Without a car the
  charger is held at its minimum. Without a status sensor a car is assumed to be
  connected.

Overload pause:

- If the charger has been at its minimum for 30 seconds and the overload has
  lasted 15 seconds: pause, remember that this integration paused it.
- Resume when every phase has had room for the minimum current for 2
  minutes and the pause has lasted at least 3 minutes.
- Unplugging clears the pause, and resumes the charger if the pause switch reads
  "off" at that moment.
- The overload pause works whether the dynamic limit is on or off.

Time window:

- With the window enabled, the dynamic limit switches on at the start and
  off at the end, but only switches off what the window switched on. A limit
  switched off by hand is switched on again at the next start; one switched
  on by hand stays on.

Charge target:

- When "Charge to target" is on and the higher of the two state of charge
  readings reaches the target while the car is charging: pause, remember
  that the target caused it.
- Turning "Charge to target" off, or a state of charge at least 1 point below
  the target, resumes a target pause, never an overload pause.
- When the measured state of charge reaches 99.5 with "Charge to target"
  off, it is switched back on.
- Missing state of charge never pauses.
- "The car is charging" comes from the car's charging-state sensor if
  configured, else from the charger status, else it is assumed.

Each pause reason is tracked separately. The charger is resumed only when
no reason remains.

## Events

`ev_opticharge_event` with a `type`: `overload_paused`, `overload_resumed`,
`target_reached`, `target_reset`, `no_data`, `data_restored`,
`limit_not_applied`.

## Repository

- `custom_components/ev_opticharge/` with the core in `core.py`.
- English README, English and Hungarian translations.
- HACS metadata, MIT licence, funding links.
- Tests for the core run with plain pytest; integration tests use
  `pytest-homeassistant-custom-component`.

## Rollout

1. Build and test.
2. Install on the author's system with the old automations switched off but
   kept.
3. Run for a few weeks.
4. Publish as experimental, with a clear statement that it does not replace
   hardware protection.

## Changes during implementation

1. Outside an overload the limit is lowered or raised only on a fresh power
   reading and a confirmed (read-back) limit. The overload reduction works
   from the measured excess and waits for neither; a lasting overload with a
   limit still unconfirmed after the read-back timeout goes to the minimum.
2. The overload pause requires the overload to have lasted the overload delay
   (15 s) and the charger to have been at its minimum for 30 s. "At minimum"
   also holds when the minimum was sent 120 s ago without confirmation. If the
   charger reports no limit, a minimum that was sent counts at once. The
   overload pause also needs the car to be charging.
3. Unplugging ends this integration's pauses. If the pause switch reads "off" at
   that moment the charger is resumed; if it reads "on" or is unknown, nothing
   is sent or remembered. One rule holds for every resume request, with or
   without a car:
   - Until the switch has read "on" since the request, the pause is still ours
     and the resume is repeated every 120 s while the switch reads "off".
   - From the first "on" the request lasts 120 s more. The first "off" within
     that time is answered with one repeated resume at once, and nothing more is
     sent. After it the request is dropped whatever the switch reads, and an
     "off" is someone else's pause.
   - If the switch is unknown and has not read "on", the request is kept and one
     resume is sent when the switch reads "off" again. While no car is
     connected it is dropped after 120 s instead.
   - A new pause of this integration clears the request.
4. A target pause resumes when the state of charge is at least 1 point below
   the target, or when "Charge to target" is switched off.
5. A pause stays this integration's until the pause switch has read "on"
   continuously for 120 s. When a resume request ends is in item 3.
6. Time window: equal start and end is an empty window; gaps over 12 hours
   change nothing; a limit switched on by hand is not switched off by the
   window.
7. The setup flow has three steps (entities, charger range, optional).
8. With no status sensor the car is assumed connected, and charging unless the
   pause switch is off. With a status sensor whose status is not yet known it
   is connected, and charging only while a phase is over the limit.
9. Replacing or removing the pause switch, or removing the entry, during a
   pause of this integration turns the old switch back on once.
10. Damaged or newer-version stored data is discarded and defaults are used.
11. A lasting overload lowers the limit by the excess or to the target, whichever
    is lower. When the car draws less than its limit, taking off the excess alone
    has no effect. The target can only lower the limit further here, so it is
    used without waiting for a fresh power reading.
12. While no car is connected the charger is held at its minimum, with the normal
    read-back retry, whether the dynamic limit is on or off. After plugging in,
    the limit rises by the normal stability and interval rules.
13. When the clock is set back, remembered times that would be in the future
    become the current time and the timers of lasting conditions start over, as
    after a restart. A power reading dated in the future does not count as fresh.
14. Recalculation happens on the 10-second tick only, not on every input change,
    so a lasting overload is acted on after about 20 to 30 s. A change of one of
    the integration's own settings is acted on at once.

## Left to the builder

- Exact names of options and translation keys.
- How state survives a restart (pause reasons and the window flag must).
- Polling interval of the control loop (chosen: every 10 seconds, see item 14
  above).
