# Changelog

A new version number in `manifest.json` is released by itself once all checks have passed, with its section here as the notes.
Versions before 0.4.1 are described on the [releases page](https://github.com/adkulik/ha-ev-opticharge/releases).

## 0.5.0

- New status "Charger offline". When the charger cannot be reached for 60 seconds, the status and the card say so instead of
  "Waiting for a car". Being unavailable counts by itself, unless the charger still reports its status.
- New optional setting: states meaning the charger is offline. Some chargers show one when they lose their connection, such as
  "Disconnected" on a Wallbox. Set it under the integration's options; nothing changes for you if you leave it empty.
- A lost connection no longer reads as unplugging. The integration remembers the car and its own pause, so charging does not
  start again at the charge target after a short outage.
- While the charger is out of reach the minimum current is requested, and regulation goes on from there once it is back.
- New events: `charger_offline` and `charger_online`.

## 0.4.2

- README: new header (logo and one row of badges) and a Support section with Buy Me a Coffee and GitHub Sponsors. Nothing else has changed.

## 0.4.1

- HACS and the Marketplace now install from a zip file attached to the release, so downloads are counted. Nothing else has
  changed.
