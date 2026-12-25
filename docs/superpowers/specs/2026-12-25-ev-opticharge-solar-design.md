# Solar surplus, solar headroom and gentler restarts — design

Date: 2026-12-25. Release: 0.4.0.

## Intent

Users asked for three things: charging from solar power that would otherwise be
exported, using the room that solar power leaves on the main fuse, and not
switching the car's charger off and on in quick succession.

## Goals

- Charging can follow the exported power, with a limit on what the grid adds.
- A charger that may go above the phase limit does so when solar power covers
  the difference.
- Repeated pauses get longer. Pausing itself is never delayed.
- With surplus charging off and the charger's maximum not above the phase
  limit, regulation is as in 0.3.0, except for the length of a pause.

## Non-goals

- Forecasts, tariffs, and switching between one and three phases.
- Steering a home battery. A battery that absorbs the surplus hides it from
  the meter, so the battery goes first.
- Any promise about electrical protection.

## Anti-goals

- Raising the limit because of a reading that is old or assumed.
- A car that does not charge while nothing says why.

## Approaches considered

**When the surplus is below the charger's minimum**

1. Pause. Simple, but on three phases the minimum is about 4.1 kW, which many
   installations rarely export.
2. **Let the grid add up to a set amount (chosen by the owner).** Zero gives
   approach 1.
3. Never go below the minimum. Charges from the grid at night as well.

**Where the surplus comes from**

1. **The grid meter's power, plus what the charger draws (chosen).** It is the
   only source that already contains the house.
2. The phase currents. Many meters report them without a direction.
3. Solar production. It does not contain the house load.

**Restarts**

1. **A minimum pause that doubles when pauses repeat (chosen).**
2. A longer fixed pause. Too long for one overload, too short for many.
3. A maximum number of pauses per hour. Reaching it would mean either not
   protecting the fuse or giving up on charging.

## 1. Gentler restarts

- New option "Minimum pause", 3 to 60 minutes, 10 by default. It replaces the
  fixed 3 minutes, for existing entries too.
- It applies to overload and surplus pauses. They share one counter and one
  start time. Charge target pauses are not affected and do not count.
- A pause that starts within 2 hours of the previous resume lasts twice as long
  as the one before, up to 60 minutes. After 2 hours without a pause, or when
  the car is unplugged, the next one has the set length again.
- The other conditions for resuming stay: the minimum pause is a lower bound.
- Counter, start and last resume survive a restart.
- Ending the pause by hand with the charger's own switch works as before.

## 2. Surplus charging

**Requirements.** A grid power reading, the charger's power sensor and its pause
switch. Without the last two the step below is not shown.

**Setup.** One new step, `surplus`, after `optional`; every field may stay empty:

- Grid power sensor. Positive means import.
- Export power sensor, for meters with separate values. Net import is then the
  first minus the second.
- "Positive means export", for a single sensor with the opposite sign. With an
  export sensor it is refused with an error.
- Phases the car charges on, 1 to 3; the number of current sensors by default.

**Controls**, created only when a grid power sensor is set:

- Switch "Solar surplus charging", off by default.
- Number "Grid assistance", 0 to 11 kW in steps of 0.1, 0 by default.

**Calculation.** Surplus = the charger's power − net import. It is averaged over
2 minutes. A sample taken while the charger's power reading is older than the
last applied limit is left out, because the two do not belong together.

**Limit.** The surplus divided by the voltage and the number of phases, rounded
down to whole amps, but at least the charger's minimum. The final limit is the
lower of this and the one the phases allow, so the phase limit always holds.
Grid assistance only fills the gap up to the minimum. Above the minimum the
limit follows the surplus alone. Changes are at least 120 seconds apart; the
average replaces the rule that a value must be stable for 60 seconds.

**Pause and resume.** "Enough" means surplus + grid assistance ≥ the power of
the charger's minimum.

- Not enough for 5 minutes while charging: pause.
- Enough for 5 minutes, room on every phase and the minimum pause over: resume.
- Both 5 minute timers also run without a car. So a car plugged in at night
  starts and is paused at the next check, not after 5 minutes.
- Switching surplus charging off ends a surplus pause at once.

**With the other controls**

- It works only while "Dynamic limit" is on. Otherwise the charger stays at its
  minimum as today, and a surplus pause ends.
- Overload, charge target and surplus each can hold a pause. Charging resumes
  when none does.
- If the grid power is missing for 60 seconds while surplus charging is on, the
  `no_data` rule applies: minimum current. A surplus pause that is already held
  stays, and stays the status shown, until there is data again.

## 3. Solar headroom

Example: a 16 A phase limit, the car draws 16 A, the meter shows 14 A because
solar power supplies 2 A. The charger may go to 18 A.

Today the house load is never taken as less than zero, which stops this. It may
become negative, per phase, when all of this holds:

- the charger is charging and its power is measured, not assumed;
- that reading and the phase currents belong to the present limit and were
  reported at most 3 minutes ago. Otherwise a car that draws less than allowed,
  or a slow meter, would look like solar power.

The phase with the least room decides. The charger's configured maximum is the
upper bound. Above the phase limit one change raises by at most 2 A.

There is no switch for it. It has an effect only where the charger's maximum is
set above the phase limit. The setup text for that maximum has to say that the
charger's own cable and breaker must be rated for it, as the phase limit does
not protect them.

When solar power drops, the grid current can exceed the phase limit until the
overload rule acts, normally 20 to 30 seconds plus the charger's reaction time.
The README has to say so.

If the phase currents have no direction, export looks like load. That gives a
lower limit, never a higher one. To resume from a pause, net export of at least
the charger's minimum counts as room when no phase current is negative, or strong
export would hold the pause.

## What the user sees

- Status `paused_surplus` ("Waiting for sun"). Order when several pauses are
  held: overload, target, surplus.
- Events `surplus_paused` and `surplus_resumed`.
- Status attributes: surplus, power needed for the minimum, and the earliest
  time of a resume while an overload or surplus pause is held.
- Card, only when surplus charging is set up: a third switch chip, the grid
  assistance in the settings, and a sentence such as "Waiting for sun: 1.8 kW
  surplus, 4.1 kW needed, 2 kW may come from the grid."
- Card, for overload and surplus pauses: "Earliest restart: 14:20."
- All texts in English and Hungarian.

## Errors and edge cases

- Existing entries need no action. New options have defaults and the entry
  version stays 1.
- Removing the grid sensor from the options removes the two new entities and
  ends a surplus pause.
- After the clock is set back, the timers start over as today.

## Testing

- Core, without Home Assistant: doubling, cap and reset of pauses; surplus with
  passing clouds, at night, with and without assistance; missing and old
  readings; headroom with solar power against a car that draws less than
  allowed; a sudden loss of solar power while above the phase limit.
- A simulated day with changing clouds: pauses are counted and never closer
  together than the rules allow.
- Setup and options flow, entities, restart in the middle of a pause.
- Card: texts and logic, and one look in a real browser.
- The existing tests pass unchanged, except those that pin the 3 minute pause.

## Left to the builder

- How the 2 minute average is computed and stored.
- Names of internal fields and the split into files.
