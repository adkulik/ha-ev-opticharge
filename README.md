<p align="center"><img src="https://raw.githubusercontent.com/adkulik/ha-ev-opticharge/main/custom_components/ev_opticharge/brand/icon.png" alt="EV OptiCharge logo" width="128"></p>

# EV OptiCharge

[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=adkulik&repository=ha-ev-opticharge&category=integration)
[![GitHub release](https://img.shields.io/github/v/release/adkulik/ha-ev-opticharge)](https://github.com/adkulik/ha-ev-opticharge/releases)
[![License](https://img.shields.io/github/license/adkulik/ha-ev-opticharge)](LICENSE)
[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-adkulik-FFDD00?logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/adkulik)
[![GitHub Sponsors](https://img.shields.io/badge/GitHub%20Sponsors-adkulik-EA4AAA?logo=githubsponsors&logoColor=white)](https://github.com/sponsors/adkulik)

A Home Assistant custom integration that lowers an EV charger's current when
your house connection gets close to its limit, pauses charging when an overload
does not go away, and stops at a chosen state of charge. It can also follow the
solar power that would otherwise be exported.

It needs no charger or meter specific code: you pick entities that your charger,
meter and car integrations already provide.

## Safety

> **EV OptiCharge is experimental and does not replace hardware protection.**
> Your installation must be safe without it: breakers, fuses and the charger's
> own limits have to be set up correctly.
>
> It is tested with automated tests against Home Assistant 2026.10. Experience on
> real installations is still very limited, and **surplus charging and solar
> headroom have only been tested in simulations.**

Keep in mind:

- It only regulates while Home Assistant is running. When it stops, or the
  integration is removed or disabled, the charger keeps the last current limit
  it was given. A pause stays in place too, except that removing the integration
  turns the pause switch back on.
- It does not react instantly. It recalculates every 10 seconds only, and an
  overload has to last at least 15 seconds, so a lasting overload is acted on
  after about 20 to 30 seconds. The charger then needs time to apply the change.
- Without a charger status sensor and without a charger power sensor it only
  reacts after an overload has happened. The charger's limit is then subtracted
  from the phase currents even when no car is drawing, so the house load looks
  too low and the limit drifts up.
- With solar headroom (see below) a cloud can put the grid current above the
  phase limit until the overload rule acts and the charger follows.
- The phase limit protects the house connection, not the charger's own cable and
  breaker. The charger's maximum current must never be above what those are rated
  for.
- A meter reading counts as missing only if its entity does not exist, is
  unavailable or unknown, or if its value is not a finite number or has a unit
  that cannot be converted. A sensor that keeps showing an old value is believed.
- Without a pause switch it cannot stop an overload that remains at the
  charger's minimum current.

This project is not affiliated with any charger or car maker.

## What it does

**Load regulation.** The house load on each phase is the measured current minus
the charger's share. The charger gets what is left up to the phase limit, within
its own minimum and maximum.

- A phase above the limit for at least 15 seconds lowers the charger's limit by
  the excess, in whole amps, or to the target current if that is lower.
- Outside an overload the limit moves only after the new value has been stable
  for 60 seconds and at least 120 seconds after the previous change.
- Every change is read back. A change that has not taken effect after
  120 seconds is sent again, or dropped if there is no longer room for it.
- If meter data is missing for more than 60 seconds (this also applies right
  after Home Assistant starts), the charger is set to its minimum and a
  `no_data` event fires. With a power sensor configured, a
  missing power reading during charging counts too.
- While no car is connected the charger is held at its minimum. A limit set by
  hand in that time is set back. After plugging in, the limit rises by the rules
  above. That can happen soon, as the 60 and 120 seconds also run without a car.

**Overload pause.** If the charger is charging, has been at its minimum for
30 seconds, and a phase has been above the limit for at least 15 seconds,
charging is paused. It
resumes when every phase has had room for the minimum current for 2 minutes and
the minimum pause is over.

**Minimum pause.** Cars do not like being switched off and on in quick
succession, so a pause for an overload or a missing surplus lasts at least
10 minutes; you can set 3 to 60. If the next pause starts within 2 hours of the
last one's end, its minimum is twice as long, up to 60 minutes. Two hours without
a pause, or unplugging the car, bring it back to the set length. Pausing itself is
never delayed.

**Solar surplus.** With "Solar surplus charging" on, the charger follows the power
that would otherwise be exported: the charger's own power minus what is taken from
the grid, averaged over 2 minutes. The phase limit applies all the same.

- The limit is what the surplus covers, rounded down to whole amps, and changes at
  most every 2 minutes.
- Charging is paused when the surplus has not covered the charger's minimum
  current for 5 minutes. On three phases 6 A take about 4.1 kW, on one phase about
  1.4 kW. A car plugged in without enough surplus is paused at the next check.
- **Grid assistance** is what the grid may add to reach that minimum. Above the
  minimum it adds nothing. At 0 kW only the sun counts.
- Charging resumes when there has been enough for 5 minutes, every phase has had
  room for 2 minutes and the minimum pause is over. Switching surplus charging off
  resumes at once.
- It only works while "Dynamic limit" is on. While that is off the charger is held
  at its minimum and draws from the grid, and a surplus pause ends. **So with the
  time window, the car charges at its minimum from the grid once the window
  ends.** Leave the time window off if you only want solar power.
- If the grid's power is missing for 60 seconds the charger goes to its minimum.
  A surplus pause that is already there stays until the sensor is back; the
  `no_data` event tells you.
- If you resume a surplus pause by hand with the charger's own switch, charging
  is paused again after some minutes. Switch surplus charging off instead.
- A home battery that takes the surplus hides it from the meter, so it goes first.

**Solar headroom.** If the car draws 16 A while the meter shows 14 A, solar power
covers 2 A and the house connection still has room. The charger may then go above
the phase limit, up to its maximum current, by at most 2 A per change. This needs
a charger power sensor and phase current sensors that have all reported within the
last 3 minutes, and one current sensor for every phase the car charges on. It has
no switch: it only matters if the charger's maximum is set above the phase limit.

**Charge target.** With "Charge to target" on, charging is paused when the state
of charge reaches the target while the car is charging. It resumes when the state
of charge is at least 1 point below the target, or when "Charge to target" is
switched off. If there are two state of charge sensors, the higher value counts.
A missing state of charge never pauses charging. With "Charge to target" off,
it is switched back on once the main state of charge sensor shows 99.5 % or
more.

Unplugging the car ends the integration's pauses. The charger is resumed if the
pause switch reads "off" at that moment. If the switch is unavailable or still "on" when the car is
unplugged, nothing is sent, then or later: if the charger turns out to be paused
after that, turn the switch on yourself.

A resume is repeated every 120 seconds until the pause switch has read "on". It
is given up if the switch becomes unavailable while the car is unplugged. A
pause that someone else made is left alone, with one exception: within about two
minutes after the integration resumed the charger, it can be undone once, because
it looks like a switch that briefly shows an old state.

**Time window.** With "Use time window" on, "Dynamic limit" is switched on at the
window start and off at the window end. The end only switches off what the start
switched on, so a "Dynamic limit" you switched on yourself stays on. It is on
after setup: switch it off once if the window should control it. The window acts
at its start and end times; turning it on in between changes nothing until the
next one. Equal start and end times make an empty window.

## Requirements

- Home Assistant 2026.10 or newer.
- One to three current sensors, one per phase of the house connection.
- A `number` entity that sets the charger's maximum current in amps.
- For pausing and the charge target: a `switch` entity where "on" allows
  charging. For the charge target also a state of charge sensor in percent.

## Installation

The repository is added to the Marketplace as a custom repository. This button opens it in your
Marketplace (or HACS) and offers to add it:

[![Open your Home Assistant instance and open EV OptiCharge in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=adkulik&repository=ha-ev-opticharge&category=integration)

Or add it by hand:

**Home Assistant 2026.11 or newer**

1. Go to **Settings** > **Marketplace** and select **Add from link**. The
   Marketplace asks you to connect a GitHub account if you have not yet.
2. Enter `https://github.com/adkulik/ha-ev-opticharge` and select **Add**.
3. Open EV OptiCharge and install it.
4. Restart Home Assistant.

**Home Assistant 2026.10 (HACS)**

1. In HACS, open the menu and select **Custom repositories**.
2. Add `https://github.com/adkulik/ha-ev-opticharge` with the type
   **Integration**.
3. Download EV OptiCharge and restart Home Assistant.

Then go to **Settings** > **Devices & services** > **Add integration** and choose
**EV OptiCharge**, or use this button:

[![Open your Home Assistant instance and start setting up EV OptiCharge.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ev_opticharge)

## Configuration

Setup has three to six steps: the last three only appear for the sensors you
picked. All of it can be changed later with **Configure** on the integration.

### Charger and meter

| Field | Description |
| --- | --- |
| Phase current sensors | One to three, one per phase. |
| Charger current limit | The `number` entity that sets the charger's maximum current. One entry per entity. |
| Phase limit | Highest current allowed on any phase. Default 16 A. |

### Charger current range

| Field | Description |
| --- | --- |
| Minimum current | Lowest current the charger accepts. Suggested from the number entity, otherwise 6 A. |
| Maximum current | Highest current the charger may use. Suggested from the number entity, otherwise 16 A. If it is above the phase limit it is only used while solar power covers the difference; see Safety. |

### Optional entities

| Field | Description |
| --- | --- |
| Phase voltage sensors | In the same order as the current sensors. 230 V is assumed without them. |
| Charger power sensor | Used to work out the charger's share of the phase currents. |
| Charger status sensor | A `sensor` or `binary_sensor`. Its states are chosen in the next step. |
| Charger pause switch | On means charging is allowed. |
| Minimum pause | 3 to 60 minutes. Default 10. |
| State of charge sensor | Battery level in percent. |
| Estimated state of charge sensor | Second source for when the first updates rarely. |
| Car charging state sensor | The car's own view of whether it is charging. Its states are chosen in a later step. |

### Solar surplus charging

Shown when a charger power sensor and a pause switch were picked. Leave the
sensors empty if you do not need it.

| Field | Description |
| --- | --- |
| Grid power sensor | Power taken from the grid as the meter sees it. Negative while exporting, if one sensor shows both. |
| Export power sensor | Only for meters that show the exported power in a sensor of its own. |
| Positive means export | For a single sensor that is positive while exporting. |
| Phases the car charges on | 1 to 3. Suggested: the number of current sensors. |

### The charger's states

Shown when a charger status sensor was picked. You choose which of its states
mean that a car is connected and which mean that it is charging. Both lists are
required.

A third list is optional: the states that mean the charger is offline. Use it if
your charger shows a state of its own when it loses its connection, such as
"Disconnected" on a Wallbox. On other chargers the same word can mean that the
car is unplugged; leave the list empty then. A charger whose limit entity is
unavailable counts as offline without any setting, unless its status sensor still
shows something else.

While the charger is offline nothing can be regulated. The integration remembers
the car and its own pause, sends no new pause or resume, and asks for the minimum
current after 60 seconds. Whether that reaches the charger depends on its
integration; until it is back it may go on at its last limit.

The step names what the sensor shows right now, and offers the states it says
it has, the one it shows now and those it showed in the last 14 days. A state
that has not occurred yet can be typed in. Without recorded history the list is
shorter and the step says so.

### The car's states

Shown when a car charging state sensor was picked: the states in which the car
itself says it is charging. Filled in the same way.

### Things to get right

- **Include the charger's "paused" state among the connected states.** Otherwise
  a pause reads as unplugged, so the pause ends, and then happens again.
- There is a guard for when that state is missing all the same. If the same
  unlisted state follows the integration's own pause three times within
  30 minutes, it is treated as "car connected" from then on, and the pause
  stays. Up to two needless resumes can happen before that. Only a state that
  appears within 5 minutes of the pause counts, so unplugging the car later
  during a pause is never taken for this. You are told by a
  `states_incomplete` event and by an entry under **Settings** > **Repairs**
  that names the state. If it is right, add the state to the connected states.
  If the state really means that no car is connected, open the options and
  save them unchanged: saving the options always forgets what was learned.
  A charger that takes longer than 5 minutes to show its paused state, or that
  repeats the cycle less often than three times in 30 minutes, is not caught.
- A typed state has to match what the sensor reports exactly, including
  capitals (see Developer tools > States).
- **The entry is identified by the limit entity's ID.** If you rename that
  entity, open the integration's options and select it again. Select any other
  renamed entity again too.
- Without a status sensor the car is assumed to be connected, and to be charging
  unless the pause switch is off.
- The charger is assumed to draw equally on every configured phase: the power
  reading is divided between them, and without a power sensor the charger's
  current limit is subtracted on each of them. If the charger or the car uses one
  phase but three current sensors are configured, charging can therefore be
  slower than your connection allows.

## Entities

| Entity | Type | Description |
| --- | --- | --- |
| Dynamic limit | switch | On: the current follows the house load. Off: the charger is held at its minimum. The overload pause works either way. Default on. |
| Charge to target | switch | On: stop at the target. Off: charge to full. Default on. |
| Use time window | switch | Lets the time window switch "Dynamic limit". Default off. |
| Charge target | number | 10 to 100 %. Default 80 %. |
| Window start | time | Default 22:00. |
| Window end | time | Default 06:00. |
| Solar surplus charging | switch | On: follow the solar surplus. Default off. Only with a grid power sensor. |
| Grid assistance | number | 0 to 11 kW. Default 0. Only with a grid power sensor. |
| Target current | sensor | The charger current that fits beside the house load and, if switched on, the solar surplus. |
| Status | sensor | See below. |
| Overload | binary sensor | A phase is above the limit right now. |

The values you set are kept over restarts.

### Status values

If several apply, the first in this order is shown:

1. `charger_offline`
2. `no_data`, only while "Dynamic limit" is on, a car is connected and there is
   no surplus pause
3. `paused_overload`
4. `paused_target`
5. `paused_surplus`
6. `off`
7. `waiting`
8. `reducing`
9. `monitoring`

So a pause is shown even while "Dynamic limit" is off, and missing data is then
only reported by the `no_data` event.

| Value | Shown as | Meaning |
| --- | --- | --- |
| `off` | Off | "Dynamic limit" is off; the charger is held at its minimum. |
| `monitoring` | Monitoring | Regulating, no lasting overload. |
| `reducing` | Reducing | A phase has been above the limit for 15 seconds or more. |
| `waiting` | Waiting for a car | No car is connected; the charger is held at its minimum. |
| `paused_overload` | Paused: overload | Paused by the integration because of an overload. |
| `paused_target` | Paused: target reached | Paused by the integration at the charge target. |
| `paused_surplus` | Paused: waiting for sun | Paused by the integration because there is not enough solar surplus. |
| `no_data` | No data | Meter data has been missing for 60 seconds or more. |
| `charger_offline` | Charger offline | The charger has been out of reach for 60 seconds or more. |

## Dashboard card

![The EV OptiCharge card in a light and a dark theme](docs/images/card.png)

The integration comes with its own dashboard card; there is nothing else to
install. The picture is a rendering of the card outside Home Assistant.

The card shows:

- the status and one sentence on what is happening and why
- one rail per phase: the solid part is the house, the hatched part is the
  charger, and the vertical line is the per-phase limit; a phase above the
  limit turns red
- while paused for an overload or a missing surplus, the earliest time of a
  restart
- the switches, and under **Settings** the charge target, the grid assistance
  and the start and end of the time window; the ones for solar power only when
  surplus charging is set up

To add it, edit a dashboard, choose **Add card** and pick **EV OptiCharge**.
With one EV OptiCharge set up there is nothing to configure. With several,
choose the device in the card's editor. In YAML:

```yaml
type: custom:ev-opticharge-card
device_id: <the ID of an EV OptiCharge device>  # only needed with several
```

Things to know:

- The card shows the integration's own numbers. They are attributes of the
  **Status** sensor (`phases`, `phase_limit`, `limit`, `soc` and a few more),
  are updated every 10 seconds and are not kept in the history.
- The target switch and slider only appear when a pause switch and a
  state-of-charge sensor are configured, because the integration cannot stop
  at a target without them.
- After updating the integration, reload the browser tab or restart the
  mobile app so that the new card is loaded.
- If the card cannot be set up (for example because Home Assistant runs
  without its frontend), a warning is logged and charging control goes on
  without it.
- Because of these attributes the **Status** sensor now reports a change about
  every 10 seconds, not only when the status itself changes. An automation
  that triggers on this sensor should name the states it waits for (`to:` or
  `from:`), or use the events described below; a bare state trigger would fire
  on every update.
- Without a charger status sensor the integration only assumes that a car is
  charging. The card then names the charger's limit and makes no claim about
  the car.

## Events

The integration sends no notifications itself. It fires `ev_opticharge_event`
with a `type` and the `entry_id`:

| Type | When |
| --- | --- |
| `overload_paused` | Charging was paused because of an overload. |
| `overload_resumed` | The overload pause ended with the car still connected. |
| `surplus_paused` | Charging was paused because of too little solar surplus. |
| `surplus_resumed` | The surplus pause ended with the car still connected. |
| `target_reached` | The charge target was reached and charging is paused. |
| `target_reset` | "Charge to target" was switched back on because the battery is full. |
| `no_data` | Required readings have been missing for 60 seconds. |
| `data_restored` | The readings are back. |
| `charger_offline` | The charger has been out of reach for 60 seconds. |
| `charger_online` | The charger can be reached again. |
| `limit_not_applied` | The charger did not apply a current limit within 120 seconds. |
| `states_incomplete` | A state that is not set up as "connected" kept following the integration's pause and is now treated as connected. The event also carries the `state`. |

Example notification automation:

```yaml
alias: EV charging notifications
triggers:
  - trigger: event
    event_type: ev_opticharge_event
actions:
  - action: notify.notify
    data:
      title: EV OptiCharge
      message: "Charging event: {{ trigger.event.data.type }}"
mode: queued
```

## Limitations

- One charger per meter.
- No forecasts, no tariffs and no switching between one and three phases.
- It does not control a home battery.

## Support

This integration is free and will stay free. If you find it useful, you can support further development:

<a href="https://buymeacoffee.com/adkulik"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee" height="50"></a>
<a href="https://github.com/sponsors/adkulik"><img src="https://raw.githubusercontent.com/adkulik/ha-ev-opticharge/main/images/github-sponsors-button.png" alt="Sponsor on GitHub" height="50"></a>

## Licence

[MIT](LICENSE)
