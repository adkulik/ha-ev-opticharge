# Charger offline: design

**Why.** A Wallbox reads "Disconnected" when it loses its cloud connection, not when the car is unplugged ("Ready").
EV OptiCharge took that as unplugging: it showed "Waiting for a car", forgot its own pause and asked to resume charging.

**What.**
- Offline: the status is one of the optional `offline_states`, or the status is not known and the limit entity is
  unavailable. A known status decides, as some limit entities are unavailable just because no car is connected. The list has
  no default, because on other chargers "disconnected" means an unplugged car.
- From the first moment: the last known car and charging state are kept, and nothing is sent to the pause switch.
- After 60 seconds: status `charger_offline`, event `charger_offline`, and the minimum current is requested. Regulation goes
  on from the minimum once the charger is back (event `charger_online`).
- The status comes before all others. While offline the charger's share of the phase currents is not shown.

**Approaches.** Chosen: ask for the minimum during an outage, as before. Rejected: keep the last limit, which charges faster
after an outage but may overload a phase first. Rejected: only a new label, which leaves the forgotten pause.

**Not solved.** A charger that is controlled through a cloud cannot be regulated without a connection.
