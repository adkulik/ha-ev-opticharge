# EV OptiCharge

A Home Assistant custom integration (domain `ev_opticharge`) that lowers an EV charger's current limit when the house connection gets close to its limit on any phase, pauses charging when an overload does not go away, and stops at a chosen state of charge. It works only with entities the user picks; it has no charger or meter specific code.

This code controls a high-current load. It is experimental and does not replace breakers or fuses, but a wrong decision can still trip a main fuse or leave a car uncharged. Correctness matters more here than anything else.

## Layout

- `custom_components/ev_opticharge/core.py`: the regulation logic as pure functions, without Home Assistant. This is where decisions are made.
- `controller.py`: runs the logic every 10 seconds and writes the result to the charger. `readings.py` turns entity states into the logic's settings and readings; `states.py` collects the states a sensor can show, to choose from during setup.
- `frontend/ev-opticharge-card.js`: the dashboard card, plain JavaScript without a build step.
- `tests/`: pytest tests (`test_core_*.py` for the logic), `tests/js/` for the card (`node --test`).
- `docs/superpowers/`: design specs and plans. They explain why the code is the way it is.

## Rules for changes

- Fail safe. The README's "Safety" and "What it does" sections say how missing readings, overloads and the charger's minimum current are handled. A change must not make the limit rise on missing, non-finite or unconvertible readings, and must keep the limit inside the configured range.
- Keep decisions in `core.py` and keep it free of Home Assistant imports, so that every rule can be tested without a running instance.
- A change to the regulation comes with a test in `tests/test_core_*.py` that fails without it.
- The README's "Safety" section lists what the integration does not do. If a change alters any of that, update the section.
- Texts live in `strings.json` and are mirrored in `translations/en.json` and `translations/hu.json`.
- Checks that must pass: `ruff check .`, `ruff format --check .`, `pytest -q`, `node --test "tests/js/*.test.mjs"`, plus hassfest and HACS validation. Line length is 88, target Python 3.14.

## When you review a pull request

- Look for real defects first: wrong behaviour, unhandled `unavailable` / `unknown` / missing values, blocking I/O in the event loop, exceptions that would break setup or an update, and secrets (passwords, tokens, API keys, coordinates) that reach logs or diagnostics.
- Say what breaks and for whom. Skip style remarks that a formatter or linter would settle.
- Check that every user-visible text has both an English and a Hungarian version, and that the two say the same thing.
- If a change alters behaviour that the README describes, the README must change in the same pull request.
- Do not ask for new dependencies, new configuration options or wider refactors unless the change needs them.
- For every change to the regulation, ask what happens on stale data, on a restart of Home Assistant mid-charge, and when the charger ignores a command. Say so if the pull request does not cover it.
