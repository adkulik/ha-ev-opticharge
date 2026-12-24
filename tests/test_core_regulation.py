"""Tests for the regulation over time."""

import pytest

from custom_components.ev_opticharge.core import Memory, Settings, step
from tests.helpers import at, events, limits, run

SETTINGS = Settings()
WITH_POWER = Settings(has_power=True)


# Overload


@pytest.mark.parametrize(
    ("currents", "limit", "expected"),
    [
        pytest.param((19, 3, 3), 16, 13, id="whole-amps"),
        pytest.param((18.2, 3, 3), 16, 13, id="excess-rounds-up"),
        pytest.param((30, 3, 3), 16, 6, id="not-below-minimum"),
        pytest.param((19, 18, 3), 16, 13, id="two-phases-use-the-highest"),
        pytest.param((17, 3, 3), 32, 16, id="not-above-maximum"),
    ],
)
def test_overload_lowers_limit_after_delay(currents, limit, expected):
    decisions, memory = run(
        SETTINGS, [at(t, currents, limit, charging=True) for t in (0, 14, 15)]
    )

    assert limits(decisions) == [None, None, expected]
    assert [d.status for d in decisions] == ["monitoring", "monitoring", "reducing"]
    assert all(d.overload for d in decisions)
    assert (memory.set_value, memory.set_at) == (expected, 15)


def test_current_at_the_limit_is_no_overload():
    decisions, _ = run(SETTINGS, [at(t, (16, 3, 3)) for t in (0, 15, 30)])

    assert limits(decisions) == [None] * 3
    assert not any(d.overload for d in decisions)


def test_overload_delay_restarts_after_a_gap():
    decisions, _ = run(
        SETTINGS, [at(0, (19,)), at(10, (16,)), at(12, (19,)), at(26, (19,))]
    )

    assert limits(decisions) == [None] * 4


def test_missing_reading_does_not_restart_overload_delay():
    timeline = [at(t, (amps,), charging=True) for t, amps in ((0, 19), (10, None))]

    decisions, _ = run(SETTINGS, [*timeline, at(15, (19,), charging=True)])

    assert limits(decisions) == [None, None, 13]


@pytest.mark.parametrize("power_age", [0, 500])
def test_overload_goes_straight_to_the_target_when_the_car_draws_less(power_age):
    """The car takes 16 A of the 32 A it may use, beside 3 A of house load."""
    settings = Settings(has_power=True, charger_max=32)
    timeline = [
        at(t, (19,), 32, charging=True, power_w=16 * 230, power_at=t - power_age)
        for t in (0, 14, 15, 40)
    ]

    decisions, _ = run(settings, timeline)

    assert limits(decisions) == [None, None, 13, None]
    assert {d.target for d in decisions} == {13}


def test_overload_without_a_charging_car_goes_to_the_minimum():
    # Nothing of the 19 A is the charger's, so there is no room for more.
    decisions, _ = run(SETTINGS, [at(t, (19,), 16) for t in (0, 15)])

    assert limits(decisions) == [None, 6]


def test_known_target_never_softens_a_reduction():
    # The car is credited with more than it draws, so the target is too high.
    timeline = [
        at(t, (19,), 10, charging=True, power_w=20 * 230, power_at=t) for t in (0, 15)
    ]

    decisions, _ = run(WITH_POWER, timeline)

    assert decisions[1].target == 16
    assert limits(decisions) == [None, 7]


def test_reductions_keep_a_gap():
    over = (19, 18, 3)
    decisions, _ = run(
        SETTINGS,
        [at(t, over, charging=True) for t in (0, 15)]
        + [at(t, over, 13, charging=True) for t in (20, 34, 35)],
    )

    assert limits(decisions) == [None, 13, None, None, 10]


@pytest.mark.parametrize(
    ("currents", "expected"),
    [
        pytest.param((19,), None, id="same-excess"),
        pytest.param((18,), None, id="smaller-excess-does-not-raise"),
        pytest.param((21,), 11, id="larger-excess"),
    ],
)
def test_overload_while_reduction_is_unconfirmed(currents, expected):
    memory = Memory(over_since=0, set_value=13, set_at=15, seen_limit=16)

    decisions, after = run(SETTINGS, [at(35, currents, charging=True)], memory)

    assert limits(decisions) == [expected]
    if expected is None:
        assert after.set_at == 15  # the read-back timer keeps running


@pytest.mark.parametrize(
    ("set_value", "expected"),
    [
        pytest.param(12, 9, id="from-last-sent"),
        pytest.param(6, 6, id="minimum-sent-long-ago"),
        pytest.param(None, 6, id="nothing-known"),
    ],
)
def test_overload_with_unknown_limit(set_value, expected):
    memory = Memory(set_value=set_value, set_at=None if set_value is None else -500)

    timeline = [
        at(t, (19,), None, charging=True, power_w=16 * 230, power_at=t) for t in (0, 15)
    ]

    decisions, _ = run(WITH_POWER, timeline, memory)

    assert limits(decisions) == [None, expected]


@pytest.mark.parametrize("limit", [5, 6])
def test_overload_at_or_below_minimum_sends_nothing(limit):
    decisions, _ = run(SETTINGS, [at(t, (19,), limit) for t in (0, 15, 40)])

    assert limits(decisions) == [None] * 3
    assert decisions[-1].status == "reducing"


def test_overload_cancels_unconfirmed_raise():
    memory = Memory(set_value=16, set_at=0, seen_limit=6)

    decisions, _ = run(SETTINGS, [at(t, (19,), 6) for t in (10, 25)], memory)

    assert limits(decisions) == [None, 6]


def test_overload_right_after_raise_waits_only_the_delay():
    memory = Memory(set_value=16, set_at=0, seen_limit=16)

    decisions, _ = run(SETTINGS, [at(t, (19,), charging=True) for t in (1, 16)], memory)

    assert limits(decisions) == [None, 13]


def test_reductions_keep_a_gap_when_the_overload_returns():
    over = [at(t, (19,), 13, charging=True) for t in (17, 32, 34, 35)]
    timeline = [at(t, (19,), charging=True) for t in (0, 15)]
    timeline += [at(16, (13,), 13, charging=True), *over]

    decisions, _ = run(SETTINGS, timeline)

    assert limits(decisions) == [None, 13, None, None, None, None, 10]


def sent(decisions, timeline):
    """Return (time, limit) of every limit sent."""
    return [
        (r.now, d.set_limit)
        for r, d in zip(timeline, decisions, strict=True)
        if d.set_limit is not None
    ]


def test_lasting_overload_with_frozen_limit_goes_to_minimum():
    timeline = [
        at(t, (19 if t <= 15 else 18,), charging=True) for t in (0, *range(15, 601, 5))
    ]

    decisions, _ = run(SETTINGS, timeline)

    assert sent(decisions, timeline) == [
        (15, 13),
        (135, 6),
        (255, 6),
        (375, 6),
        (495, 6),
    ]
    assert {d.events for d in decisions if d.set_limit == 6} == {("limit_not_applied",)}


def test_lasting_overload_with_unknown_limit_repeats_minimum():
    timeline = [at(t, (26,), None) for t in range(0, 501, 5)]

    decisions, _ = run(SETTINGS, timeline)

    assert sent(decisions, timeline) == [
        (15, 6),
        (135, 6),
        (255, 6),
        (375, 6),
        (495, 6),
    ]
    assert events(decisions) == [()] * len(timeline)


def test_unknown_limit_stops_repeating_when_the_overload_ends():
    timeline = [at(t, (26,), None) for t in (0, 15)]
    timeline += [at(t, (10,), None) for t in range(20, 401, 10)]

    decisions, _ = run(SETTINGS, timeline)

    assert sent(decisions, timeline) == [(15, 6)]


# Moving to the target


def test_raise_needs_stable_target():
    timeline = [at(0, (9,), 8), at(30, (4,), 8), at(89, (4,), 8), at(90, (4,), 8)]

    decisions, memory = run(SETTINGS, timeline)

    assert limits(decisions) == [None, None, None, 12]
    assert [d.target for d in decisions] == [7, 12, 12, 12]
    assert decisions[-1].status == "monitoring"
    assert (memory.set_value, memory.set_at) == (12, 90)


def test_raise_needs_time_since_last_change():
    memory = Memory(set_value=8, set_at=0, seen_limit=8)

    decisions, _ = run(SETTINGS, [at(t, (4,), 8) for t in (10, 119, 120)], memory)

    assert limits(decisions) == [None, None, 12]


def charging(now, power_at, limit=8, house=4):
    """Return a charging snapshot whose power matches the limit."""
    return at(
        now,
        (house + limit,),
        limit,
        charging=True,
        power_w=limit * 230,
        power_at=power_at,
    )


@pytest.mark.parametrize("stale", [None, 90, 105, 110])
def test_raise_while_charging_needs_power_after_confirmation(stale):
    memory = Memory(set_value=8, set_at=100, seen_limit=8)

    decisions, _ = run(
        WITH_POWER,
        [charging(110, stale), charging(220, stale), charging(230, 111)],
        memory,
    )

    assert limits(decisions) == [None, None, 12]


def test_power_reading_from_the_future_allows_no_raise():
    # Left from before the clock was set back.
    memory = Memory(set_value=8, set_at=0, seen_limit=8, confirmed_at=0)
    timeline = [charging(120, 1000), charging(180, 1000), charging(190, 185)]

    decisions, _ = run(WITH_POWER, timeline, memory)

    assert limits(decisions) == [None, None, 12]


def test_power_between_send_and_confirmation_allows_no_raise():
    def reading(now, amps, limit, power_at, power_amps):
        return at(
            now,
            (10 + amps,),
            limit,
            charging=True,
            power_w=power_amps * 230,
            power_at=power_at,
        )

    timeline = [
        reading(0, 16, 16, -30, 16),
        reading(15, 16, 16, -30, 16),  # 6 is sent
        reading(60, 16, 16, 60, 16),  # new power reading, limit not applied yet
        reading(75, 6, 16, 60, 16),  # applied: the old power hides the house load
        reading(105, 6, 6, 60, 16),  # reported
        reading(135, 6, 6, 60, 16),
        reading(149, 6, 6, 60, 16),
        reading(150, 6, 6, 150, 6),
        reading(300, 6, 6, 240, 6),
    ]

    decisions, memory = run(WITH_POWER, timeline)

    assert sent(decisions, timeline) == [(15, 6)]
    assert decisions[5].target == 16  # what the outdated power suggests
    assert memory.confirmed_at == 105


def closed_loop(offset, start, house):
    """Run a slow charger for 1800 s; return (time, limit) of every limit sent.

    A limit is applied after 60 s and reported after 90 s; the power reading
    updates every 90 s, shifted by the offset. The first entry is the start.
    """
    memory = Memory()
    sends = [(-1000, start)]
    power_w, power_at = start * 230, -10

    def in_effect(now, delay):
        return [value for when, value in sends if when + delay <= now][-1]

    for now in range(0, 1801, 5):
        amps = in_effect(now, 60)
        if now % 90 == offset:
            power_w, power_at = amps * 230, now
        readings = at(
            now,
            (house(now) + amps,),
            in_effect(now, 90),
            charging=True,
            power_w=power_w,
            power_at=power_at,
        )
        decision, memory = step(WITH_POWER, readings, memory)
        if decision.set_limit is not None:
            sends.append((now, decision.set_limit))
    return sends


@pytest.mark.parametrize("offset", range(0, 90, 10))
def test_slow_charger_is_not_raised_on_old_power(offset):
    sends = closed_loop(offset, start=16, house=lambda now: 10 if now < 900 else 2)

    assert [value for _, value in sends] == [16, 6, 14]
    assert sends[-1][0] >= 900


def test_no_raise_after_adoption_until_new_power():
    memory = Memory(set_value=12, set_at=0, seen_limit=12, confirmed_at=5)
    timeline = [charging(t, p) for t, p in ((50, 50), (170, 50), (180, 51))]

    decisions, adopted = run(WITH_POWER, timeline[:1], memory)
    assert adopted.confirmed_at == 50

    decisions, _ = run(WITH_POWER, timeline, memory)
    assert limits(decisions) == [None, None, 12]


def test_raise_without_charging_ignores_power_age():
    memory = Memory(set_value=8, set_at=0, seen_limit=8)

    decisions, _ = run(WITH_POWER, [at(t, (4,), 8) for t in (60, 120)], memory)

    assert limits(decisions) == [None, 12]


@pytest.mark.parametrize("stale", [None, 50, 60])
def test_lowering_to_target_while_charging_needs_fresh_power(stale):
    memory = Memory(set_value=12, set_at=0, seen_limit=12)
    timeline = [
        charging(t, power_at, limit=12, house=4.5)
        for t, power_at in ((60, stale), (120, stale), (200, stale), (210, 61))
    ]
    settings = Settings(has_power=True, phase_limit=16.5, charger_max=11)

    decisions, _ = run(settings, timeline, memory)

    assert limits(decisions) == [None, None, None, 11]


@pytest.mark.parametrize(
    ("settings", "is_charging", "expected"),
    [
        pytest.param(WITH_POWER, True, None, id="charging-with-power-sensor"),
        pytest.param(WITH_POWER, False, 6, id="not-charging"),
        pytest.param(SETTINGS, True, 6, id="no-power-sensor"),
    ],
)
def test_lowering_to_target_with_unknown_limit(settings, is_charging, expected):
    memory = Memory(set_value=12, set_at=0, seen_limit=12, confirmed_at=50)
    timeline = [
        at(t, (15.5,), None, charging=is_charging, power_w=1000, power_at=t)
        for t in (200, 260)
    ]

    decisions, _ = run(settings, timeline, memory)

    assert limits(decisions) == [None, expected]


def test_overload_does_not_need_fresh_power():
    memory = Memory(set_value=12, set_at=0, seen_limit=12, confirmed_at=50)
    timeline = [charging(t, 10, limit=12, house=7) for t in (60, 75)]

    decisions, _ = run(WITH_POWER, timeline, memory)

    assert limits(decisions) == [None, 9]


@pytest.mark.parametrize("offset", range(0, 90, 10))
def test_confirmed_raise_is_not_undone_by_old_power(offset):
    """Closed loop on a quiet house: one raise to the target, then nothing."""
    sends = closed_loop(offset, start=6, house=lambda now: 2)

    assert [value for _, value in sends] == [6, 14]


@pytest.mark.parametrize("set_value", [None, 8])
def test_no_raise_from_unknown_limit(set_value):
    memory = Memory(set_value=set_value, set_at=None if set_value is None else -500)

    decisions, _ = run(SETTINGS, [at(t, (4,), None) for t in (0, 60, 200)], memory)

    assert limits(decisions) == [None] * 3


def test_unsigned_export_goes_to_minimum():
    decisions, _ = run(SETTINGS, [at(t, (10, 10, 10)) for t in (0, 30, 60)])

    assert limits(decisions) == [None, None, 6]
    assert {d.target for d in decisions} == {6}


# Disabled and not connected


def test_disabled_holds_minimum_without_resending_every_tick():
    decisions, _ = run(SETTINGS, [at(t, enabled=False) for t in (0, 10, 119, 120, 130)])

    assert limits(decisions) == [6, None, None, 6, None]
    assert {d.status for d in decisions} == {"off"}
    assert events(decisions) == [(), (), (), ("limit_not_applied",), ()]


def test_disabled_at_minimum_sends_nothing():
    decisions, _ = run(SETTINGS, [at(t, limit=6, enabled=False) for t in (0, 200)])

    assert limits(decisions) == [None, None]


def test_disabled_with_nothing_known_sends_nothing():
    decisions, _ = run(SETTINGS, [at(0, limit=None, enabled=False)])

    assert limits(decisions) == [None]


def test_disabling_right_after_a_raise_goes_to_minimum():
    memory = Memory(set_value=16, set_at=0, seen_limit=16)

    decisions, _ = run(SETTINGS, [at(5, enabled=False)], memory)

    assert limits(decisions) == [6]


def test_disabled_overrules_manual_change():
    memory = Memory(set_value=6, set_at=0, seen_limit=6)

    decisions, _ = run(SETTINGS, [at(200, enabled=False)], memory)

    assert limits(decisions) == [6]
    assert events(decisions) == [()]


@pytest.mark.parametrize("enabled", [True, False])
def test_disconnecting_sends_the_minimum_until_it_is_applied(enabled):
    timeline = [at(0, enabled=enabled)] if enabled else []
    timeline += [
        at(t, (19,), connected=False, enabled=enabled) for t in (10, 25, 129, 130)
    ]
    timeline += [at(t, (3,), 6, connected=False, enabled=enabled) for t in (200, 900)]

    decisions, _ = run(SETTINGS, timeline)

    assert sent(decisions, timeline) == [(10, 6), (130, 6)]
    assert [e for d in decisions for e in d.events] == ["limit_not_applied"]
    assert decisions[-1].status == ("waiting" if enabled else "off")


def test_not_connected_overrules_manual_change():
    memory = Memory(set_value=6, set_at=0, seen_limit=6)

    decisions, _ = run(SETTINGS, [at(200, connected=False)], memory)

    assert limits(decisions) == [6]
    assert events(decisions) == [()]


def test_disconnecting_with_unknown_limit_sends_minimum_once():
    timeline = [at(t, limit=None, connected=False) for t in (0, 10, 300)]

    decisions, _ = run(SETTINGS, timeline)

    assert limits(decisions) == [6, None, None]


def test_disconnecting_cancels_unconfirmed_raise():
    memory = Memory(set_value=16, set_at=0, seen_limit=6)

    decisions, _ = run(SETTINGS, [at(10, limit=6, connected=False)], memory)

    assert limits(decisions) == [6]


def test_car_plugged_in_beside_a_high_house_load_starts_at_the_minimum():
    memory = Memory(set_value=16, set_at=-500, seen_limit=16)
    timeline = [at(0, (12,), 16, connected=False)]
    timeline += [at(t, (12,), 6, connected=False) for t in (60, 600)]
    timeline += [at(t, (18,), 6, charging=True) for t in range(610, 700, 10)]

    decisions, _ = run(SETTINGS, timeline, memory)

    assert sent(decisions, timeline) == [(0, 6)]


def test_raise_after_plugging_in_waits_for_a_stable_target():
    timeline = [at(0, (12,), 6, connected=False), at(300, (12,), 6, connected=False)]
    timeline += [at(t, (3,), 6) for t in (310, 369, 370)]

    decisions, _ = run(SETTINGS, timeline)

    assert sent(decisions, timeline) == [(370, 13)]


def test_timers_run_while_not_connected():
    timeline = [at(0, (19,), 8, connected=False), at(15, (19,), 8, charging=True)]
    decisions, _ = run(SETTINGS, timeline)
    assert [d.status for d in decisions] == ["waiting", "reducing"]

    timeline = [at(t, (None,), connected=False) for t in (0, 60)] + [at(70, (None,))]
    decisions, _ = run(SETTINGS, timeline)
    assert [d.status for d in decisions] == ["waiting", "waiting", "no_data"]


# Missing data


def test_no_data_goes_to_minimum_and_reports_once():
    gone = (3, None, 3)
    timeline = [at(0, gone), at(59, gone), at(60, gone), at(70, gone, 6), at(80)]

    decisions, memory = run(SETTINGS, timeline)

    assert limits(decisions) == [None, None, 6, None, None]
    assert events(decisions) == [(), (), ("no_data",), (), ("data_restored",)]
    assert [d.status for d in decisions[1:4]] == ["monitoring", "no_data", "no_data"]
    assert decisions[-1].status == "monitoring"
    assert (memory.no_data, memory.no_data_since) == (False, None)


def test_short_gap_is_not_reported():
    decisions, _ = run(SETTINGS, [at(0, (None,)), at(59, (None,)), at(60), at(70)])

    assert limits(decisions) == [None] * 4
    assert events(decisions) == [()] * 4


def test_no_data_with_unknown_limit_sends_minimum_once():
    decisions, _ = run(SETTINGS, [at(t, (None,), None) for t in (0, 60, 70, 300)])

    assert limits(decisions) == [None, 6, None, None]


def test_no_data_cancels_unconfirmed_raise():
    memory = Memory(set_value=16, set_at=0, seen_limit=6)

    decisions, _ = run(SETTINGS, [at(t, (None,), 6) for t in (10, 70)], memory)

    assert limits(decisions) == [None, 6]


def test_missing_power_counts_only_while_charging():
    def timeline(is_charging):
        return [at(t, limit=13, charging=is_charging) for t in (0, 30, 60)]

    decisions, _ = run(WITH_POWER, timeline(True))
    assert limits(decisions) == [None, None, 6]
    assert decisions[-1].status == "no_data"

    decisions, _ = run(WITH_POWER, timeline(False))
    assert limits(decisions) == [None] * 3
    assert decisions[-1].status == "monitoring"


def test_no_lowering_to_target_while_power_is_missing():
    settings = Settings(has_power=True, no_data_delay=300)
    timeline = [at(t, (15,), 12, charging=True) for t in (0, 60, 200)]

    assert limits(run(settings, timeline)[0]) == [None] * 3


# Read-back


def test_unapplied_limit_is_sent_again_each_timeout():
    memory = Memory(set_value=12, set_at=0, seen_limit=16)
    timeline = [at(t, (4,)) for t in (10, 119, 120, 130, 239, 240)]

    decisions, _ = run(SETTINGS, timeline, memory)

    assert limits(decisions) == [None, None, 12, None, None, 12]
    assert [i for i, e in enumerate(events(decisions)) if e] == [2, 5]
    assert decisions[2].events == ("limit_not_applied",)


def test_applied_limit_is_not_sent_again():
    memory = Memory(set_value=12, set_at=0, seen_limit=16)

    decisions, after = run(
        SETTINGS, [at(t, (4,), 12.0) for t in (90, 120, 300)], memory
    )

    assert limits(decisions) == [None] * 3
    assert events(decisions) == [()] * 3
    assert after.set_at == 0


def test_unknown_limit_is_not_judged_as_unapplied():
    memory = Memory(set_value=12, set_at=0, seen_limit=16)

    decisions, _ = run(SETTINGS, [at(200, (4,), None), at(210, (4,))], memory)

    assert limits(decisions) == [None, 12]
    assert events(decisions) == [(), ("limit_not_applied",)]


@pytest.mark.parametrize(
    ("currents", "expected"),
    [
        pytest.param((3,), 13, id="still-room"),
        pytest.param((7,), 9, id="less-room"),
        pytest.param((None,), None, id="no-reading"),
        pytest.param((17,), None, id="overload"),
    ],
)
def test_unapplied_raise_is_not_repeated_blindly(currents, expected):
    memory = Memory(set_value=13, set_at=0, seen_limit=8)

    decisions, _ = run(SETTINGS, [at(120, currents, 8)], memory)

    assert limits(decisions) == [expected]


def test_repeating_a_raise_while_charging_needs_fresh_power():
    memory = Memory(set_value=12, set_at=0, seen_limit=8, wanted=12, wanted_since=0)
    timeline = [charging(120, 110), charging(130, 110), charging(140, 125)]
    decisions, _ = run(WITH_POWER, timeline, memory)

    assert limits(decisions) == [None, None, 12]
    assert events(decisions) == [("limit_not_applied",), (), ()]


@pytest.mark.parametrize(("set_value", "expected"), [(5, 6), (20, 16)])
def test_repeated_limit_stays_in_range(set_value, expected):
    memory = Memory(set_value=set_value, set_at=0, seen_limit=32)

    decisions, _ = run(SETTINGS, [at(120, (12,), 32)], memory)

    assert limits(decisions) == [expected]


def test_unapplied_limit_is_reported_when_overload_goes_to_minimum():
    memory = Memory(over_since=0, set_value=13, set_at=15, seen_limit=16)

    decisions, _ = run(SETTINGS, [at(135, (21,))], memory)

    assert limits(decisions) == [6]
    assert events(decisions) == [("limit_not_applied",)]


# Manual change of the limit


@pytest.mark.parametrize("seen", [12, 16], ids=["confirmed", "still-pending"])
def test_manual_change_is_adopted(seen):
    memory = Memory(set_value=12, set_at=0, seen_limit=seen)
    timeline = [at(t, (4,), 10) for t in (50, 60, 120, 169, 170)]

    decisions, _ = run(SETTINGS, timeline, memory)
    _, adopted = run(SETTINGS, timeline[:1], memory)

    assert limits(decisions) == [None, None, None, None, 12]
    assert events(decisions) == [()] * 5
    assert (adopted.set_value, adopted.set_at) == (10, 50)


def test_overload_is_handled_after_manual_change():
    memory = Memory(set_value=12, set_at=0, seen_limit=12)
    timeline = [at(t, (18,), 16, charging=True) for t in (50, 64, 65)]

    decisions, _ = run(SETTINGS, timeline, memory)

    assert limits(decisions) == [None, None, 14]
