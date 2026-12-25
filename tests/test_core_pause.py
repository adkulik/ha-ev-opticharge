"""Tests for the overload pause and the charge target."""

import json
from dataclasses import asdict, replace

import pytest

from custom_components.ev_opticharge.core import Memory, Settings, step
from custom_components.ev_opticharge.storage import restore_memory
from tests.helpers import at, events, limits, run

SETTINGS = Settings(has_pause=True, min_pause=180)
OVER = (19, 3, 3)
FREE = (10, 3, 3)  # exactly the room the charger needs at its minimum


def car(now, currents=FREE, limit=6, charging=True, **readings):
    """Return a snapshot of a car charging at the minimum."""
    return at(now, currents, limit, charging=charging, **readings)


def paused(now, currents=FREE, **readings):
    """Return a snapshot of a car that the pause switch keeps from charging."""
    return car(now, currents, charging=False, **{"allowed": False, **readings})


def pauses(decisions):
    return [decision.pause for decision in decisions]


def statuses(decisions):
    return [decision.status for decision in decisions]


def commands(decisions, timeline):
    """Return (time, pause) of every pause or resume command."""
    return [
        (r.now, d.pause)
        for r, d in zip(timeline, decisions, strict=True)
        if d.pause is not None
    ]


def all_events(decisions):
    return [event for decision in decisions for event in decision.events]


def overload_paused(**changes):
    """Return the memory of an overload pause made and confirmed at time 0."""
    timeline = [car(-30, OVER, allowed=True), car(0, OVER, allowed=True), paused(5)]
    decisions, memory = run(SETTINGS, timeline)
    assert pauses(decisions) == [None, True, None]
    return replace(memory, **changes)


def target_paused():
    """Return the memory of a target pause made and confirmed at time 0."""
    timeline = [car(0, soc=80, allowed=True), paused(5, soc=80)]
    decisions, memory = run(SETTINGS, timeline)
    assert pauses(decisions) == [True, None]
    return memory


# Overload pause


@pytest.mark.parametrize("enabled", [True, False])
def test_overload_at_minimum_pauses(enabled):
    timeline = [car(t, OVER, enabled=enabled) for t in (0, 29, 30, 40)]

    decisions, memory = run(SETTINGS, timeline)

    assert pauses(decisions) == [None, None, True, None]
    assert events(decisions) == [(), (), ("overload_paused",), ()]
    assert statuses(decisions)[2:] == ["paused_overload"] * 2
    assert "paused_overload" not in statuses(decisions)[:2]
    assert (memory.paused_overload, memory.paused_overload_at) == (True, 30)


@pytest.mark.parametrize(("enabled", "status"), [(True, "reducing"), (False, "off")])
def test_overload_without_pause_switch_is_only_reported(enabled, status):
    timeline = [car(t, OVER, enabled=enabled) for t in (0, 30, 60)]

    decisions, memory = run(Settings(), timeline)

    assert pauses(decisions) == [None] * 3
    assert all(d.overload for d in decisions)
    assert decisions[-1].status == status
    assert events(decisions) == [()] * 3
    assert not memory.paused_overload


@pytest.mark.parametrize(
    "readings",
    [
        pytest.param({"currents": (16, 3, 3)}, id="no-overload"),
        pytest.param({"charging": False}, id="not-charging"),
        pytest.param({"limit": 7}, id="above-minimum"),
        pytest.param({"connected": False}, id="not-connected"),
        pytest.param({"allowed": False}, id="paused-by-someone-else"),
    ],
)
def test_no_overload_pause(readings):
    timeline = [car(t, **{"currents": OVER, **readings}) for t in (0, 30, 60)]

    decisions, memory = run(SETTINGS, timeline)

    assert pauses(decisions) == [None] * 3
    assert not memory.paused_overload


def test_time_at_minimum_counts_without_an_overload():
    decisions, _ = run(SETTINGS, [car(0), *(car(t, OVER) for t in (15, 29, 30))])

    assert pauses(decisions) == [None, None, None, True]


def test_overload_pause_needs_a_lasting_overload():
    timeline = [car(0), car(60, OVER), car(70), car(80, OVER), car(94, OVER)]

    decisions, _ = run(SETTINGS, [*timeline, car(95, OVER)])

    assert pauses(decisions) == [None] * 5 + [True]


def test_minimum_that_is_never_confirmed_counts_after_the_timeout():
    timeline = [car(t, OVER, 16) for t in range(0, 401, 5)]

    decisions, _ = run(SETTINGS, timeline)

    sent = [(r.now, d.set_limit) for r, d in zip(timeline, decisions) if d.set_limit]
    assert sent == [(15, 13), (135, 6), (255, 6), (375, 6)]
    assert commands(decisions, timeline) == [(285, True)]


def test_limit_that_left_a_confirmed_minimum_is_lowered_before_a_pause():
    timeline = [car(t, enabled=False) for t in (0, 300)]
    timeline += [car(t, OVER, 16, enabled=False) for t in range(310, 471, 10)]

    decisions, _ = run(SETTINGS, timeline, Memory(set_value=6, set_at=-300))

    assert limits(decisions)[2] == 6
    assert commands(decisions, timeline) == [(460, True)]


def test_time_at_minimum_restarts_when_the_limit_leaves_it():
    timeline = [car(0, OVER), car(20, OVER, 8), car(25, OVER), car(54, OVER)]

    decisions, _ = run(SETTINGS, [*timeline, car(55, OVER)])

    assert pauses(decisions) == [None] * 4 + [True]


def test_overload_with_one_phase_unknown_pauses():
    decisions, _ = run(SETTINGS, [car(t, (19, None, 3)) for t in (0, 30)])

    assert pauses(decisions) == [None, True]


@pytest.mark.parametrize("limit", [5, 6.4])
def test_limit_that_cannot_be_lowered_counts_as_minimum(limit):
    decisions, _ = run(SETTINGS, [car(t, OVER, limit) for t in (0, 30)])

    assert limits(decisions) == [None, None]
    assert pauses(decisions) == [None, True]


def test_unknown_limit_uses_the_last_sent_value():
    decisions, _ = run(SETTINGS, [car(t, OVER, None) for t in (0, 15, 44, 45)])

    assert limits(decisions) == [None, 6, None, None]
    assert pauses(decisions) == [None, None, None, True]


def test_nothing_known_about_the_limit_does_not_pause():
    decisions, _ = run(
        SETTINGS, [car(t, OVER, None, enabled=False) for t in (0, 30, 60)]
    )

    assert pauses(decisions) == [None] * 3


# Resume after an overload pause


def test_resume_after_minimum_pause():
    timeline = [paused(t) for t in (10, 130, 179, 180, 190)]

    decisions, memory = run(SETTINGS, timeline, overload_paused())

    assert pauses(decisions) == [None, None, None, False, None]
    assert events(decisions) == [(), (), (), ("overload_resumed",), ()]
    assert statuses(decisions) == ["paused_overload"] * 3 + ["monitoring"] * 2
    assert not memory.paused_overload


@pytest.mark.parametrize(
    "currents",
    [
        pytest.param((3, 11, 3), id="one-phase-too-high"),
        pytest.param((3, None, 3), id="one-phase-missing"),
        pytest.param((), id="no-phases"),
    ],
)
def test_resume_needs_continuous_room(currents):
    timeline = [paused(100), paused(170, currents), paused(180), paused(299)]

    decisions, _ = run(SETTINGS, [*timeline, paused(300)], overload_paused())

    assert pauses(decisions) == [None] * 4 + [False]


def test_room_ignores_float_noise():
    settings = replace(SETTINGS, phase_limit=16.1)
    memory = overload_paused()

    decisions, _ = run(settings, [paused(t, (10.1,)) for t in (10, 180)], memory)

    assert pauses(decisions) == [None, False]


@pytest.mark.parametrize(
    "flags",
    [
        pytest.param({}, id="overload"),
        pytest.param({"paused_overload": False, "paused_target": True}, id="target"),
        pytest.param({"paused_target": True}, id="both"),
    ],
)
def test_disconnecting_ends_the_pause_and_resumes(flags):
    timeline = [paused(t, connected=False) for t in (10, 20, 129, 130)]
    timeline += [at(t, limit=6, connected=False, allowed=True) for t in (140, 400)]

    decisions, after = run(SETTINGS, timeline, overload_paused(**flags))

    assert commands(decisions, timeline) == [(10, False), (130, False)]
    assert all_events(decisions) == []
    assert set(statuses(decisions)) == {"waiting"}
    assert not (after.paused_overload or after.paused_target)


def test_disconnecting_leaves_a_foreign_pause():
    timeline = [paused(t, connected=t < 10) for t in (0, 10, 200)]

    decisions, _ = run(SETTINGS, timeline)

    assert commands(decisions, timeline) == []


def test_lost_resume_is_requested_again_after_disconnecting():
    timeline = [paused(10, to_target=False)]
    timeline += [paused(t, connected=False) for t in (20, 129, 130)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [(10, False), (130, False)]


@pytest.mark.parametrize("allowed", [None, True], ids=["unknown", "on"])
@pytest.mark.parametrize("memory", [target_paused, overload_paused])
def test_disconnecting_with_the_switch_not_off_remembers_no_resume(memory, allowed):
    timeline = [
        at(t, limit=6, connected=False, allowed=allowed) for t in (10, 200, 3600)
    ]
    # Someone else's pause, seen without and then with a car.
    timeline += [paused(t, connected=t > 3700) for t in range(3610, 4300, 10)]

    decisions, after = run(SETTINGS, timeline, memory())

    assert commands(decisions, timeline) == []
    assert all_events(decisions) == []
    assert not (after.paused_overload or after.paused_target)
    assert after.pause_request is None


def test_pause_landing_after_disconnecting_is_left_alone():
    timeline = [car(0, soc=80, allowed=True), at(10, connected=False, allowed=True)]
    timeline += [paused(t, connected=False) for t in (90, 129, 130, 300)]

    decisions, _ = run(SETTINGS, timeline)

    assert commands(decisions, timeline) == [(0, True)]


@pytest.mark.parametrize("allowed", [None, True], ids=["unknown", "on"])
def test_pending_resume_expires_after_disconnecting(allowed):
    timeline = [paused(10, to_target=False)]
    timeline += [at(t, connected=False, allowed=allowed) for t in (20, 129, 130)]
    timeline += [paused(t, connected=t > 300) for t in range(140, 600, 10)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [(10, False)]


def test_resume_from_unplugging_is_kept_once_a_car_is_back():
    timeline = [paused(10, connected=False), paused(20)]
    timeline += [paused(t, allowed=None) for t in range(100, 151, 10)]
    timeline += [paused(160), *(paused(t, allowed=True) for t in (170, 290))]
    timeline += [paused(t) for t in (300, 600)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [(10, False), (160, False)]


def against_someone_else(memory, until, turns_on_at, pauses_after, **readings):
    """Return (time, pause) of every command while someone else keeps pausing.

    The switch reads "off" until turns_on_at and follows a resume from then on.
    Someone else turns it off again the given time after each "on".
    """
    sent, on_since = [], None
    for now in range(10, until, 10):
        if on_since is None and now >= turns_on_at:
            resumed = [t for t, pause in sent if not pause and t >= turns_on_at]
            if now == turns_on_at or now - 10 in resumed:
                on_since = now
        elif on_since is not None and now - on_since >= pauses_after:
            on_since = None
        extra = {name: value(now) for name, value in readings.items()}
        snapshot = paused(now, allowed=on_since is not None, **extra)
        decision, memory = step(SETTINGS, snapshot, memory)
        if decision.pause is not None:
            sent.append((now, decision.pause))
    return sent


@pytest.mark.parametrize("back_at", [600, 99999], ids=["plugged-in-again", "unplugged"])
def test_resume_is_retried_until_the_switch_has_been_on(back_at):
    timeline = [
        paused(t, connected=t >= back_at, allowed=1500 <= t < 1620)
        for t in range(10, 3000, 10)
    ]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    expected = [(t, False) for t in range(10, 1500, 120)]
    assert commands(decisions, timeline) == expected


@pytest.mark.parametrize("pauses_after", [30, 60, 90])
def test_foreign_pause_after_plugging_in_again_is_resumed_once_at_most(pauses_after):
    sent = against_someone_else(
        target_paused(),
        until=39000,
        turns_on_at=36020,
        pauses_after=pauses_after,
        connected=lambda now: now >= 36000,
    )

    assert [t for t, _ in sent if t > 36020] == [36020 + pauses_after]


@pytest.mark.parametrize("connected", [False, True], ids=["unplugged", "connected"])
def test_foreign_pause_after_a_resume_is_resumed_once_at_most(connected):
    sent = against_someone_else(
        target_paused(),
        until=3000,
        turns_on_at=20,
        pauses_after=80,
        connected=lambda now: connected,
        to_target=lambda now: False,
    )

    assert sent == [(10, False), (100, False)]


@pytest.mark.parametrize("last", [None, True, False], ids=["unknown", "on", "off"])
def test_resume_window_ends_whatever_the_switch_reads(last):
    off = {"to_target": False}
    timeline = [paused(10, **off), paused(100, allowed=True, **off)]
    timeline += [paused(220, allowed=last, **off)]
    timeline += [paused(t, **off) for t in range(230, 600, 10)]

    decisions, after = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [(10, False)]
    assert (after.pause_request, after.resume_on_at) == (None, None)


def test_resume_is_sent_when_the_switch_is_readable_again():
    off = {"to_target": False}
    timeline = [paused(10, **off)]
    timeline += [paused(t, allowed=None, **off) for t in range(20, 3610, 10)]
    timeline += [paused(t, **off) for t in range(3610, 3740, 10)]
    timeline += [paused(t, allowed=True, **off) for t in range(3740, 3800, 10)]
    timeline += [paused(t, **off) for t in range(3800, 5000, 10)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    # Until the switch reads "on" it is taken for the same pause. An
    # "off" soon after that "on" gets one more resume.
    assert commands(decisions, timeline) == [
        (10, False),
        (3610, False),
        (3730, False),
        (3800, False),
    ]


def test_resume_repeated_with_a_car_outlives_an_unknown_switch():
    timeline = [paused(10, connected=False), paused(130)]
    timeline += [paused(t, allowed=None) for t in (140, 250, 600)] + [paused(610)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [(10, False), (130, False), (610, False)]


def test_new_pause_starts_the_next_resume_afresh():
    off = {"to_target": False}
    timeline = [paused(10, **off), car(20, allowed=True, **off)]
    timeline += [car(30, soc=80, allowed=True), paused(40, soc=80)]
    timeline += [paused(t, **off) for t in (50, 170, 290)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [
        (10, False),
        (30, True),
        (50, False),
        (170, False),
        (290, False),
    ]


def test_removing_the_pause_switch_clears_pauses():
    decisions, after = run(Settings(), [car(10)], overload_paused())

    assert pauses(decisions) == [None]
    assert decisions[0].status == "monitoring"
    assert not after.paused_overload


# Charge target


@pytest.mark.parametrize(
    "readings",
    [
        pytest.param({"soc": 80}, id="measured"),
        pytest.param({"soc": 60, "soc_estimate": 81}, id="estimate-is-higher"),
        pytest.param({"soc": 81, "soc_estimate": 60}, id="measured-is-higher"),
        pytest.param({"soc_estimate": 80}, id="only-estimate"),
        pytest.param(
            {"soc": 80, "charging": False, "car_charging": True}, id="car-sensor-first"
        ),
        pytest.param({"soc": 80, "enabled": False}, id="dynamic-limit-off"),
        pytest.param({"soc": 60, "target_soc": 60}, id="other-target"),
    ],
)
def test_target_pauses(readings):
    decisions, memory = run(SETTINGS, [car(t, **readings) for t in (0, 10)])

    assert pauses(decisions) == [True, None]
    assert events(decisions) == [("target_reached",), ()]
    assert statuses(decisions) == ["paused_target"] * 2
    assert memory.paused_target


@pytest.mark.parametrize(
    "readings",
    [
        pytest.param({"soc": 79.9, "soc_estimate": 79}, id="below"),
        pytest.param({}, id="unknown"),
        pytest.param({"soc": 90, "to_target": False}, id="switched-off"),
        pytest.param({"soc": 90, "charging": False}, id="not-charging"),
        pytest.param({"soc": 90, "car_charging": False}, id="car-not-charging"),
        pytest.param(
            {"soc": 90, "car_charging": True, "connected": False},
            id="charging-elsewhere",
        ),
        pytest.param({"soc": 90, "allowed": False}, id="paused-by-someone-else"),
    ],
)
def test_no_target_pause(readings):
    decisions, memory = run(SETTINGS, [car(t, **readings) for t in (0, 300)])

    assert pauses(decisions) == [None] * 2
    assert events(decisions) == [()] * 2
    assert not memory.paused_target


def test_no_target_pause_without_pause_switch():
    decisions, memory = run(Settings(), [car(0, soc=90)])

    assert pauses(decisions) == [None]
    assert events(decisions) == [()]
    assert not memory.paused_target


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"soc": 80, "to_target": False}, id="switched-off"),
        pytest.param({"soc": 80, "target_soc": 90}, id="target-raised"),
        pytest.param({"to_target": False}, id="switched-off-with-soc-unknown"),
    ],
)
def test_target_pause_resumes(change):
    timeline = [paused(10, soc=80), paused(20, **change), paused(30, **change)]

    decisions, memory = run(SETTINGS, timeline, target_paused())

    assert pauses(decisions) == [None, False, None]
    assert events(decisions) == [()] * 3
    assert statuses(decisions) == ["paused_target", "monitoring", "monitoring"]
    assert not memory.paused_target


@pytest.mark.parametrize(
    ("readings", "expected"),
    [
        pytest.param({"soc": 79.1}, None, id="less-than-a-point-below"),
        pytest.param({"soc": 79}, False, id="a-point-below"),
        pytest.param({"soc": 70, "soc_estimate": 79.5}, None, id="estimate-is-near"),
    ],
)
def test_target_pause_has_hysteresis(readings, expected):
    timeline = [paused(10, **readings), paused(20, soc=80)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert pauses(decisions) == [expected, None]
    assert all_events(decisions) == []


def test_target_pause_stays_when_soc_becomes_unknown():
    decisions, _ = run(SETTINGS, [paused(t) for t in (10, 600)], target_paused())

    assert pauses(decisions) == [None] * 2
    assert statuses(decisions) == ["paused_target"] * 2


# Both reasons


def test_target_switched_off_during_overload_pause_does_not_resume():
    timeline = [car(0, OVER), car(30, OVER), car(40, OVER, soc=80)]
    timeline += [paused(t, soc=80, to_target=False) for t in (50, 170, 209, 210)]

    decisions, _ = run(SETTINGS, timeline)

    assert commands(decisions, timeline) == [(30, True), (210, False)]
    assert all_events(decisions) == [
        "overload_paused",
        "target_reached",
        "overload_resumed",
    ]
    assert statuses(decisions)[2:6] == ["paused_overload"] * 4


def test_overload_over_during_target_pause_does_not_resume():
    timeline = [car(0, OVER), car(30, OVER, soc=80)]
    timeline += [paused(t, soc=80) for t in (50, 210, 220)]
    timeline += [paused(230, soc=80, to_target=False)]

    decisions, _ = run(SETTINGS, timeline)

    assert commands(decisions, timeline) == [(30, True), (230, False)]
    assert decisions[1].events == ("overload_paused", "target_reached")
    assert decisions[3].events == ("overload_resumed",)
    assert statuses(decisions)[3:5] == ["paused_target"] * 2


# Back to the target after a full charge


@pytest.mark.parametrize("settings", [SETTINGS, Settings()])
def test_full_battery_switches_the_target_back_on(settings):
    timeline = [
        car(0, soc=99.4, to_target=False),
        car(10, soc=99.5, to_target=False),
        car(20, soc=99.5, charging=False),
    ]

    decisions, _ = run(settings, timeline)

    assert [d.set_to_target for d in decisions] == [None, True, None]
    assert events(decisions) == [(), ("target_reset",), ()]
    assert pauses(decisions) == [None] * 3


@pytest.mark.parametrize(
    "between",
    [
        pytest.param({"soc": 100}, id="switch-seen-on"),
        pytest.param({"soc": 99, "to_target": False}, id="battery-was-lower"),
    ],
)
def test_target_is_switched_back_on_once(between):
    full = {"soc": 100, "to_target": False, "charging": False}
    timeline = [car(t, **full) for t in (0, 10, 20)]
    timeline += [car(30, **{**full, "soc": None}), car(40, **full)]
    timeline += [car(50, **{"charging": False, **between}), car(60, **full)]

    decisions, _ = run(SETTINGS, timeline)

    assert [d.set_to_target for d in decisions] == [True] + [None] * 5 + [True]
    assert all_events(decisions) == ["target_reset"] * 2


@pytest.mark.parametrize("soc", [None, 90])
def test_estimate_alone_does_not_switch_the_target_back_on(soc):
    decisions, _ = run(SETTINGS, [car(0, soc=soc, soc_estimate=100, to_target=False)])

    assert decisions[0].set_to_target is None
    assert events(decisions) == [()]


# Pauses made by someone else


def test_foreign_pause_is_never_resumed():
    timeline = [paused(t, soc=50, to_target=False) for t in range(0, 1000, 10)]

    decisions, _ = run(SETTINGS, timeline)

    assert commands(decisions, timeline) == []


def test_pause_by_hand_after_a_resume_is_left_alone():
    timeline = [paused(180), car(200, allowed=True), car(320, allowed=True)]
    timeline += [paused(t) for t in (330, 500, 700)]

    decisions, _ = run(SETTINGS, timeline, overload_paused(free_since=10))

    assert commands(decisions, timeline) == [(180, False)]


def test_overload_after_a_resume_by_hand_pauses_again():
    timeline = [car(t, OVER, allowed=True) for t in (60, 75, 179, 180, 190)]

    decisions, memory = run(SETTINGS, timeline, overload_paused())

    assert commands(decisions, timeline) == [(180, True)]
    assert all_events(decisions) == ["overload_paused"]
    assert memory.paused_overload_at == 180


def test_resume_by_hand_ends_the_pause():
    timeline = [car(t, allowed=True) for t in (60, 179, 180, 400)]

    decisions, _ = run(SETTINGS, timeline, overload_paused())

    assert commands(decisions, timeline) == []
    assert statuses(decisions) == ["paused_overload"] * 2 + ["monitoring"] * 2


# A switch that briefly shows an old state


@pytest.mark.parametrize("charging", [False, True])
@pytest.mark.parametrize(
    ("memory", "later", "resumed_at"),
    [
        pytest.param(target_paused, {"to_target": False}, 40, id="target-off"),
        pytest.param(target_paused, {"connected": False}, 40, id="target-unplugged"),
        pytest.param(overload_paused, {}, 180, id="overload-over"),
    ],
)
def test_pause_is_still_ours_after_a_flip(memory, later, resumed_at, charging):
    timeline = [paused(10), car(20, charging=charging, allowed=True), paused(30)]
    timeline += [paused(t, **later) for t in (40, 150, 180) if t <= resumed_at]

    decisions, _ = run(SETTINGS, timeline, memory())

    assert commands(decisions, timeline) == [(resumed_at, False)]
    assert "overload_paused" not in all_events(decisions)
    assert "target_reached" not in all_events(decisions)


def test_pause_is_given_up_when_unplugged_during_a_flip():
    timeline = [at(20, connected=False, allowed=True)]
    timeline += [paused(t, connected=False) for t in (30, 139, 140)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == []


@pytest.mark.parametrize(
    ("back_at", "repeated_at"),
    [
        pytest.param(110, 110, id="before-the-timeout"),
        pytest.param(200, 200, id="after-the-timeout"),
    ],
)
def test_resume_is_repeated_after_a_flip(back_at, repeated_at):
    off = {"to_target": False}
    timeline = [paused(10, **off), car(100, allowed=True, **off)]
    timeline += [paused(t, **off) for t in range(back_at, 211, 10)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [(10, False), (repeated_at, False)]


@pytest.mark.parametrize("requested_at", [1, 3, 5, 9])
def test_flip_right_after_a_resume_is_answered_once(requested_at):
    off = {"to_target": False}
    timeline = [paused(requested_at, **off), paused(10, allowed=True, **off)]
    timeline += [paused(t, **off) for t in range(20, 600, 10)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [(requested_at, False), (20, False)]


def restored(memory, now):
    """Return the memory after a restart."""
    options = {"pause_switch": "switch.charger", "limit_entity": "number.limit"}
    stored = json.loads(json.dumps({**options, "memory": asdict(memory)}))
    return restore_memory(stored, options, now)


def test_flip_after_a_restart_that_shifts_the_steps_is_answered_once():
    off = {"to_target": False}
    _, memory = run(SETTINGS, [paused(10, **off)], target_paused())
    timeline = [paused(17, allowed=True, **off)]
    timeline += [paused(t, **off) for t in range(27, 600, 10)]

    decisions, _ = run(SETTINGS, timeline, restored(memory, 17))

    assert commands(decisions, timeline) == [(27, False)]


def test_restart_neither_extends_the_window_nor_allows_another_repeat():
    off = {"to_target": False}
    timeline = [paused(10, **off), paused(20, allowed=True, **off), paused(30, **off)]
    _, memory = run(SETTINGS, timeline[:2], target_paused())
    memory = restored(memory, 25)
    assert (memory.resume_on_at, memory.resume_repeated) == (20, False)

    _, memory = run(SETTINGS, timeline[2:], memory)
    memory = restored(memory, 35)
    assert (memory.resume_on_at, memory.resume_repeated) == (20, True)

    timeline = [paused(t, **off) for t in range(40, 600, 10)]
    decisions, after = run(SETTINGS, timeline, memory)
    assert commands(decisions, timeline) == []
    assert after.pause_request is None


def test_resume_is_done_after_the_switch_held():
    off = {"to_target": False}
    timeline = [paused(10, **off)]
    timeline += [car(t, allowed=True, **off) for t in (100, 210)]
    timeline += [paused(219, **off)]
    decisions, _ = run(SETTINGS, timeline, target_paused())
    assert commands(decisions, timeline) == [(10, False), (219, False)]

    timeline[3] = paused(220, **off)
    decisions, _ = run(SETTINGS, timeline, target_paused())
    assert commands(decisions, timeline) == [(10, False)]


def test_unknown_switch_state_neither_counts_nor_resets():
    timeline = [
        at(now, soc=80, allowed=allowed)
        for now, allowed in (
            (60, True),
            (100, True),
            (110, None),
            (300, None),
            (310, True),
            (389, True),
            (390, True),
        )
    ]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == []
    assert statuses(decisions) == ["paused_target"] * 6 + ["monitoring"]


# Slow or lost commands


def test_lost_pause_is_requested_again():
    timeline = [car(t, OVER, allowed=True) for t in (0, 30, 149, 150, 160, 269, 270)]
    timeline += [paused(t, OVER) for t in (280, 500)]

    decisions, _ = run(SETTINGS, timeline)

    assert commands(decisions, timeline) == [(30, True), (150, True), (270, True)]
    assert all_events(decisions) == ["overload_paused"]


def test_lost_resume_is_requested_again():
    timeline = [paused(t, to_target=False) for t in (10, 129, 130, 249, 250)]
    timeline += [car(260, allowed=True), car(500, allowed=True)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [(10, False), (130, False), (250, False)]


def test_unknown_switch_state_is_not_judged_as_lost():
    timeline = [car(t, OVER) for t in (0, 30, 150, 300)]

    decisions, _ = run(SETTINGS, timeline)

    assert commands(decisions, timeline) == [(30, True)]


def test_resume_is_repeated_when_an_earlier_pause_lands_late():
    timeline = [
        car(0, soc=80, allowed=True),
        car(10, soc=80, allowed=True, to_target=False),
        *(paused(t, soc=80, to_target=False) for t in (90, 129, 130)),
    ]

    decisions, _ = run(SETTINGS, timeline)

    assert commands(decisions, timeline) == [(0, True), (10, False), (130, False)]


def test_pause_survives_an_earlier_resume_landing_late():
    off = {"soc": 80, "to_target": False}
    timeline = [
        paused(10, **off),
        paused(20, soc=80, car_charging=True),
        car(90, soc=80, allowed=True),
        *(paused(t, soc=80) for t in (110, 300)),
    ]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert commands(decisions, timeline) == [(10, False), (20, True)]
    assert statuses(decisions)[1:] == ["paused_target"] * 4


def test_disconnecting_before_the_pause_applies_sends_no_resume():
    timeline = [car(0, soc=80, allowed=True), car(10, connected=False, allowed=True)]
    timeline += [car(t, allowed=True) for t in (20, 200)]

    decisions, _ = run(SETTINGS, timeline)

    assert commands(decisions, timeline) == [(0, True)]


# Regulation and status beside a pause


def test_no_data_is_shown_before_a_pause():
    timeline = [paused(t, (None,)) for t in (10, 70)]

    decisions, memory = run(SETTINGS, timeline, overload_paused())

    assert statuses(decisions) == ["paused_overload", "no_data"]
    assert memory.paused_overload


def test_regulation_keeps_running_during_a_pause():
    timeline = [paused(t, (4, 3, 3), soc=80) for t in (10, 70)]

    decisions, _ = run(SETTINGS, timeline, target_paused())

    assert limits(decisions) == [None, 12]
    assert statuses(decisions) == ["paused_target"] * 2
