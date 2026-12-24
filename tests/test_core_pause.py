"""Tests for the overload pause and the charge target."""

from dataclasses import replace

import pytest

from custom_components.ev_opticharge.core import Settings
from tests.helpers import at, events, limits, run

SETTINGS = Settings(has_pause=True)
OVER = (19, 3, 3)
FREE = (10, 3, 3)  # exactly the room the charger needs at its minimum


def car(now, currents=FREE, limit=6, charging=True, **readings):
    """Return a snapshot of a car charging at the minimum."""
    return at(now, currents, limit, charging=charging, **readings)


def paused(now, currents=FREE, **readings):
    """Return a snapshot of a car that the pause switch keeps from charging."""
    return car(now, currents, charging=False, allowed=False, **readings)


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
    decisions, _ = run(SETTINGS, [car(0), car(29, OVER), car(30, OVER)])

    assert pauses(decisions) == [None, None, True]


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


def test_disconnecting_clears_pauses_without_a_command():
    memory = overload_paused(paused_target=True)
    timeline = [paused(10, connected=False), paused(300), paused(600)]

    decisions, after = run(SETTINGS, timeline, memory)

    assert pauses(decisions) == [None] * 3
    assert events(decisions) == [()] * 3
    assert statuses(decisions) == ["waiting", "monitoring", "monitoring"]
    assert not (after.paused_overload or after.paused_target)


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
    timeline = [paused(180), car(200, allowed=True), *map(paused, (210, 400, 600))]

    decisions, _ = run(SETTINGS, timeline, overload_paused(free_since=10))

    assert commands(decisions, timeline) == [(180, False)]


def test_overload_after_a_resume_by_hand_pauses_again():
    timeline = [car(t, OVER, allowed=True) for t in (60, 70)]

    decisions, memory = run(SETTINGS, timeline, overload_paused())

    assert commands(decisions, timeline) == [(60, True)]
    assert all_events(decisions) == ["overload_paused"]
    assert memory.paused_overload_at == 60


def test_resume_by_hand_ends_the_pause():
    timeline = [car(t, allowed=True) for t in (60, 300)]

    decisions, _ = run(SETTINGS, timeline, overload_paused())

    assert commands(decisions, timeline) == []
    assert statuses(decisions) == ["monitoring"] * 2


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


def test_disconnecting_drops_an_unanswered_request():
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
