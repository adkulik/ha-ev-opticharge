"""Tests of the control core while the charger cannot be reached."""

from dataclasses import replace

from custom_components.ev_opticharge.core import Memory, Settings, phase_split
from tests.helpers import at, events, limits, run

SETTINGS = Settings(has_pause=True, has_power=True)


def gone(now, **readings):
    """Return a charging car whose charger is out of reach."""
    defaults = {"limit": None, "allowed": None, "power_w": None, "charging": True}
    return at(now, offline=True, **{**defaults, **readings})


def paused_memory():
    return Memory(paused_target=True, set_value=6, set_at=0, seen_limit=6)


def test_it_is_reported_after_a_minute_and_once():
    timeline = [gone(t) for t in (0, 59, 60, 70, 600)]
    timeline.append(at(610, allowed=True))
    decisions, _ = run(SETTINGS, timeline)
    assert events(decisions) == [
        (),
        (),
        ("charger_offline",),
        (),
        (),
        ("charger_online",),
    ]
    assert [d.status for d in decisions[2:5]] == ["charger_offline"] * 3
    assert "charger_offline" not in (decisions[0].status, decisions[1].status)
    assert decisions[-1].status == "monitoring"


def test_a_short_outage_is_not_reported_and_sends_nothing():
    timeline = [gone(0), gone(50), at(55, allowed=True)]
    decisions, _ = run(SETTINGS, timeline, Memory(set_value=16, set_at=-900))
    assert events(decisions) == [(), (), ()]
    assert limits(decisions) == [None] * 3


def test_the_minimum_is_requested_once():
    memory = Memory(set_value=13, set_at=-900, seen_limit=13)
    decisions, _ = run(SETTINGS, [gone(t) for t in range(0, 600, 10)], memory)
    assert [value for value in limits(decisions) if value is not None] == [6]
    assert limits(decisions)[6] == 6


def test_it_is_raised_again_once_the_charger_is_back():
    memory = Memory(set_value=13, set_at=-900, seen_limit=13)
    timeline = [gone(t) for t in range(0, 130, 10)]
    timeline += [
        at(t, (9, 9, 9), 6, charging=True, allowed=True, power_w=4140, power_at=t)
        for t in range(130, 300, 10)
    ]
    decisions, _ = run(SETTINGS, timeline, memory)
    assert [value for value in limits(decisions) if value is not None] == [6, 13]


def test_a_limit_that_is_not_applied_is_no_fault_while_offline():
    timeline = [gone(t, limit=13) for t in range(0, 600, 10)]
    decisions, _ = run(SETTINGS, timeline, Memory(set_value=13, set_at=-900))
    assert not any("limit_not_applied" in d.events for d in decisions)


def test_a_target_pause_survives_and_is_not_resumed():
    timeline = [at(0, limit=6, allowed=False, soc=80)]
    timeline += [gone(t, charging=False, soc=80) for t in range(10, 900, 10)]
    timeline += [at(t, limit=6, allowed=False, soc=80) for t in range(900, 1200, 10)]
    decisions, memory = run(SETTINGS, timeline, paused_memory())
    assert [d.pause for d in decisions] == [None] * len(decisions)
    assert memory.paused_target
    assert decisions[-1].status == "paused_target"


def test_a_car_that_left_meanwhile_ends_the_pause():
    timeline = [gone(t, charging=False, soc=80) for t in (0, 60)]
    timeline.append(at(70, limit=6, allowed=False, soc=80, connected=False))
    decisions, memory = run(SETTINGS, timeline, paused_memory())
    assert [d.pause for d in decisions] == [None, None, False]
    assert not memory.paused_target


def test_no_pause_is_sent_while_offline():
    timeline = [gone(t, currents=(20, 3, 3), limit=6) for t in range(0, 600, 10)]
    decisions, memory = run(SETTINGS, timeline, Memory(set_value=6, set_at=-900))
    assert {d.pause for d in decisions} == {None}
    assert not memory.paused_overload


def test_a_target_reached_while_offline_pauses_afterwards():
    timeline = [gone(t, soc=81) for t in (0, 60)]
    timeline.append(at(70, limit=6, charging=True, allowed=True, soc=81, power_w=0))
    decisions, _ = run(SETTINGS, timeline)
    assert [d.pause for d in decisions] == [None, None, True]


def test_missing_power_of_an_offline_charger_is_no_missing_data():
    decisions, _ = run(SETTINGS, [gone(t) for t in (0, 60, 120)])
    assert not any("no_data" in d.events for d in decisions)


def test_missing_meter_data_is_still_told():
    timeline = [gone(t, currents=(None, 3, 3)) for t in (0, 60)]
    decisions, _ = run(SETTINGS, timeline)
    assert decisions[1].events == ("no_data", "charger_offline")
    assert decisions[1].status == "charger_offline"


def test_it_is_shown_while_the_dynamic_limit_is_off():
    decisions, _ = run(SETTINGS, [gone(t, enabled=False) for t in (0, 60)])
    assert [d.status for d in decisions] == ["off", "charger_offline"]


def test_the_surplus_average_ignores_a_charger_out_of_reach():
    settings = replace(SETTINGS, has_surplus=True)
    memory = Memory(surplus_w=7000, surplus_at=-10)
    timeline = [gone(t, grid_w=3000, power_w=0, surplus=True) for t in (0, 300)]
    _, memory = run(settings, timeline, memory)
    assert memory.surplus_w == 7000


def test_the_split_is_not_known_while_offline():
    assert phase_split(SETTINGS, gone(0, currents=(5, None))) == (
        (5, None, None),
        (None, None, None),
    )


def test_a_minimum_lost_in_the_outage_is_sent_again_on_return():
    memory = Memory(set_value=13, set_at=-900, seen_limit=13)
    timeline = [gone(t) for t in range(0, 310, 10)]
    timeline.append(at(310, limit=13, allowed=True))
    decisions, _ = run(SETTINGS, timeline, memory)
    assert decisions[-1].set_limit == 6
    assert decisions[-1].events == ("charger_online",)


def test_a_lost_minimum_does_not_wait_for_the_read_back_time():
    memory = Memory(set_value=13, set_at=-900, seen_limit=13)
    timeline = [gone(t) for t in (0, 60, 70)] + [at(80, limit=13, allowed=True)]
    decisions, _ = run(SETTINGS, timeline, memory)
    assert limits(decisions) == [None, 6, None, 6]


def test_the_surplus_has_to_prove_itself_again_after_an_outage():
    settings = replace(SETTINGS, has_surplus=True)
    memory = Memory(surplus_w=0, surplus_at=-10, short_since=-10)
    timeline = [gone(t, grid_w=3000, surplus=True) for t in range(0, 600, 10)]
    timeline.append(
        at(600, charging=True, allowed=True, grid_w=3000, power_w=0, surplus=True)
    )
    decisions, _ = run(settings, timeline, memory)
    assert decisions[-1].pause is None
