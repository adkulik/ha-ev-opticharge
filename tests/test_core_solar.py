"""Tests for repeated pauses, surplus charging and solar headroom."""

import itertools
from dataclasses import replace

import pytest

from custom_components.ev_opticharge.core import (
    Memory,
    Readings,
    Settings,
    step,
)

SETTINGS = Settings(has_pause=True, has_power=True, has_surplus=True)
# Three phases at 230 V: 6 A take 4140 W.
MINIMUM_W = 6 * 3 * 230


class Plant:
    """A house with solar power, a meter and a charger that answers late.

    The charger applies a limit one step after it was sent and its power sensor
    reports every 30 seconds, like a polled one.
    """

    def __init__(self, settings=SETTINGS, **controls):
        self.settings = settings
        self.controls = {"surplus": True, **controls}
        self.memory = Memory()
        self.now = 0
        self.limit = settings.charger_min
        self.sent = None
        self.allowed = True
        self.connected = True
        self.house_a = 1.0
        self.solar_a = 0.0
        self.car_max = 99
        self.power_w = 0.0
        self.power_at = 0
        self.power_stuck = False
        self.power_on_change = False
        self.currents_every = 10
        self.currents_at = 0
        self.metered = 0.0
        self.unsigned = False
        self.grid_known = True
        self.log = []

    @property
    def draw(self):
        """Return the car's current on each phase."""
        if not (self.connected and self.allowed):
            return 0
        return min(self.limit, self.car_max)

    @property
    def current(self):
        return self.house_a + self.draw - self.solar_a

    def tick(self):
        self.now += 10
        if self.sent is not None:
            self.limit, self.sent = self.sent, None
        if self.now % 30 == 0 and not self.power_stuck:
            changed = self.power_w != self.draw * 690
            if changed or not self.power_on_change:
                self.power_w, self.power_at = self.draw * 690, self.now
        if self.now % self.currents_every == 0:
            self.metered, self.currents_at = self.current, self.now
        readings = Readings(
            now=self.now,
            currents=(abs(self.metered) if self.unsigned else self.metered,) * 3,
            currents_at=self.currents_at,
            limit=self.limit,
            power_w=self.power_w,
            power_at=self.power_at,
            connected=self.connected,
            charging=self.connected and self.allowed,
            allowed=self.allowed,
            grid_w=self.current * 690 if self.grid_known else None,
            **self.controls,
        )
        decision, self.memory = step(self.settings, readings, self.memory)
        self.sent = decision.set_limit
        if decision.pause is not None:
            self.allowed = not decision.pause
        self.log.append((self.now, decision))
        return decision

    def run(self, seconds):
        """Let time pass; return the last decision."""
        for _ in range(seconds // 10):
            decision = self.tick()
        return decision

    def wait(self, allowed):
        """Let time pass until charging is allowed or paused."""
        for _ in range(3000):
            if self.allowed is allowed:
                return self.log[-1][1]
            self.tick()
        raise AssertionError(f"allowed never became {allowed}")

    def events(self):
        return [event for _, decision in self.log for event in decision.events]

    def commands(self):
        return [(t, d.pause) for t, d in self.log if d.pause is not None]


# Repeated pauses

OVERLOADED = 11.0  # beside 6 A for the car this is above 16 A


def overload_once(plant):
    """Overload the plant until it pauses, then make room until it resumes.

    Returns how long the pause lasted.
    """
    plant.house_a = OVERLOADED
    plant.wait(False)
    start = plant.now
    plant.house_a = 1.0
    plant.wait(True)
    return plant.now - start


def plain():
    return Plant(replace(SETTINGS, has_surplus=False), surplus=False)


def test_repeated_pauses_get_longer_up_to_an_hour():
    plant = plain()
    assert [overload_once(plant) for _ in range(5)] == [600, 1200, 2400, 3600, 3600]


def test_a_pause_after_two_quiet_hours_has_the_set_length_again():
    plant = plain()
    assert overload_once(plant) == 600
    plant.run(7200)
    assert overload_once(plant) == 600


def test_a_pause_within_two_hours_is_doubled():
    plant = plain()
    assert overload_once(plant) == 600
    plant.run(7000)
    assert overload_once(plant) == 1200


def test_unplugging_forgets_earlier_pauses():
    plant = plain()
    overload_once(plant)
    plant.connected = False
    plant.run(20)
    plant.connected = True
    assert overload_once(plant) == 600


def test_the_minimum_pause_is_a_setting():
    plant = Plant(replace(SETTINGS, has_surplus=False, min_pause=3600), surplus=False)
    assert [overload_once(plant) for _ in range(2)] == [3600, 3600]


def test_a_pause_ended_by_hand_counts():
    plant = plain()
    plant.house_a = OVERLOADED
    plant.wait(False)
    plant.house_a = 1.0
    plant.run(60)
    plant.allowed = True
    plant.run(600)
    assert "overload_resumed" not in plant.events()
    assert overload_once(plant) == 1200


def test_a_target_pause_does_not_count():
    plant = plain()
    plant.controls |= {"soc": 80, "target_soc": 80}
    plant.run(20)
    assert not plant.allowed
    plant.controls["soc"] = 70
    plant.run(20)
    assert plant.allowed
    assert overload_once(plant) == 600


def test_the_earliest_restart_is_told_while_paused():
    plant = plain()
    plant.house_a = OVERLOADED
    decision = plant.wait(False)
    assert decision.restart_at == plant.now + 600
    plant.house_a = 1.0
    plant.run(600)
    assert plant.tick().restart_at is None


def test_an_overload_is_still_acted_on_at_once():
    plant = plain()
    overload_once(plant)
    started = plant.now
    plant.house_a = OVERLOADED
    plant.wait(False)
    assert plant.now - started <= 90


# Surplus charging


def test_without_surplus_a_new_car_is_paused_at_the_next_check():
    plant = Plant()
    plant.connected = False
    plant.run(600)
    assert plant.commands() == []
    plant.connected = True
    decision = plant.run(20)
    assert not plant.allowed
    assert decision.status == "paused_surplus"
    assert plant.events() == ["surplus_paused"]


def test_too_little_surplus_pauses_after_five_minutes():
    plant = Plant()
    plant.solar_a = 12
    plant.run(1800)
    assert plant.allowed
    dark = plant.now
    plant.solar_a = 2
    plant.wait(False)
    # The average needs a little time to fall below the minimum.
    assert 300 <= plant.now - dark <= 480


def test_a_short_cloud_does_not_pause():
    plant = Plant()
    plant.solar_a = 12
    plant.run(1800)
    plant.solar_a = 2
    plant.run(180)
    plant.solar_a = 12
    plant.run(1800)
    assert plant.commands() == []


def test_the_limit_follows_the_surplus():
    plant = Plant()
    plant.solar_a = 10.5  # 1 A for the house leaves 9.5 A
    plant.run(3600)
    assert plant.limit == 9
    plant.solar_a = 14.5
    plant.run(3600)
    assert plant.limit == 13
    plant.solar_a = 8.5
    plant.run(3600)
    assert plant.limit == 7


def test_the_limit_changes_at_most_every_two_minutes():
    plant = Plant()
    for minute in range(120):
        plant.solar_a = 9 + 5 * (minute % 7 < 3)
        plant.run(60)
    changes = [t for t, d in plant.log if d.set_limit is not None]
    assert len(changes) > 3
    assert min(b - a for a, b in itertools.pairwise(changes)) >= 120


def test_the_phase_limit_holds_over_the_surplus():
    plant = Plant()
    plant.settings = replace(plant.settings, surplus_phases=1)
    # The grid meter says there is plenty while the phases are busy.
    plant.house_a = 8
    plant.solar_a = 0
    plant.run(10)
    readings = Readings(
        now=20,
        currents=(14.0,) * 3,
        limit=6,
        power_w=6 * 690,
        power_at=20,
        charging=True,
        allowed=True,
        grid_w=-20000,
        surplus=True,
    )
    decision, _ = step(plant.settings, readings, Memory())
    assert decision.target == 8


@pytest.mark.parametrize(
    ("assist_w", "charges"), [(0, False), (2000, False), (2200, True)]
)
def test_the_grid_may_add_up_to_the_set_amount(assist_w, charges):
    plant = Plant(grid_assist_w=assist_w)
    plant.connected = False
    plant.solar_a = 1 + 2000 / 690  # 2 kW surplus, 4.14 kW needed
    plant.run(600)
    plant.connected = True
    plant.run(1800)
    assert plant.allowed is charges


def test_grid_assistance_adds_nothing_above_the_minimum():
    plant = Plant(grid_assist_w=5000)
    plant.solar_a = 10.5
    plant.run(3600)
    assert plant.limit == 9


def test_enough_surplus_resumes_after_the_minimum_pause():
    plant = Plant()
    plant.run(400)
    assert not plant.allowed
    paused_at = plant.commands()[0][0]
    plant.solar_a = 12
    plant.wait(True)
    assert plant.now - paused_at == 600
    assert plant.events() == ["surplus_paused", "surplus_resumed"]


def test_surplus_has_to_last_five_minutes_before_charging_resumes():
    plant = Plant()
    plant.run(3000)
    bright = plant.now
    plant.solar_a = 12
    plant.wait(True)
    assert 300 <= plant.now - bright <= 480


def test_switching_surplus_charging_off_resumes_at_once():
    plant = Plant()
    plant.run(400)
    assert not plant.allowed
    plant.controls["surplus"] = False
    plant.tick()
    assert plant.allowed


def test_switching_the_dynamic_limit_off_ends_a_surplus_pause():
    plant = Plant()
    plant.run(400)
    plant.controls["enabled"] = False
    decision = plant.tick()
    assert plant.allowed
    assert decision.status == "off"
    plant.run(1200)
    assert plant.allowed
    assert plant.limit == 6


def test_unplugging_ends_a_surplus_pause():
    plant = Plant()
    plant.run(400)
    plant.connected = False
    plant.tick()
    assert plant.allowed
    assert not plant.memory.paused_surplus


def test_missing_grid_power_sets_the_minimum_and_does_not_pause():
    plant = Plant()
    plant.solar_a = 14
    plant.run(3600)
    assert plant.limit > 6
    plant.grid_known = False
    decision = plant.run(120)
    assert decision.status == "no_data"
    assert plant.limit == 6
    plant.solar_a = 0
    plant.run(1800)
    assert plant.allowed


def test_missing_grid_power_keeps_a_surplus_pause():
    plant = Plant()
    plant.run(400)
    plant.grid_known = False
    plant.solar_a = 14
    decision = plant.run(3600)
    assert not plant.allowed
    # Not "no_data": that would read as charging at the minimum.
    assert decision.status == "paused_surplus"
    assert decision.surplus_w is None
    assert "no_data" in plant.events()


def test_missing_grid_power_does_not_matter_without_surplus_charging():
    plant = Plant(surplus=False)
    plant.grid_known = False
    decision = plant.run(600)
    assert decision.status == "monitoring"
    assert plant.limit > 6


def test_no_restart_into_an_overload():
    plant = Plant()
    plant.run(400)
    plant.house_a, plant.solar_a = 40, 26  # 14 A on each phase
    plant.memory = replace(plant.memory, surplus_w=9000.0)
    plant.controls["grid_assist_w"] = 20000
    plant.run(1800)
    assert not plant.allowed


def test_an_overload_pause_goes_over_into_a_surplus_pause():
    plant = Plant()
    plant.solar_a = 12
    plant.run(1200)
    plant.house_a = 40  # overload and no surplus either
    plant.wait(False)
    plant.house_a = 5
    plant.solar_a = 0
    plant.run(3600)
    assert [pause for _, pause in plant.commands()] == [True]
    assert plant.tick().status == "paused_surplus"


def test_resuming_by_hand_is_respected_for_five_minutes():
    plant = Plant()
    plant.run(1000)
    assert not plant.allowed
    plant.allowed = True
    by_hand = plant.now
    plant.wait(False)
    assert plant.now - by_hand >= 300


def test_a_day_with_changing_clouds_pauses_rarely():
    plant = Plant()
    for minute in range(8 * 60):
        # Sun and cloud take turns at a pace that suits the timers badly.
        plant.solar_a = 12 if minute % 24 < 12 else 2
        plant.run(60)
    commands = plant.commands()
    pauses = [t for t, pause in commands if pause]
    resumes = [t for t, pause in commands if not pause]
    lengths = [b - a for a, b in zip(pauses, resumes, strict=False)]
    assert pauses
    assert len(pauses) <= 10
    assert min(lengths) >= 600
    for number, length in enumerate(lengths):
        assert length >= min(600 * 2**number, 3600)


def test_the_decision_tells_the_surplus_and_what_is_needed():
    plant = Plant()
    plant.solar_a = 5
    decision = plant.run(1200)
    assert decision.surplus_w == pytest.approx(4 * 690, abs=30)
    assert decision.surplus_needed_w == MINIMUM_W


def test_one_phase_needs_a_third_of_the_power():
    plant = Plant(replace(SETTINGS, surplus_phases=1))
    assert plant.run(20).surplus_needed_w == 6 * 230


def test_a_power_reading_from_before_a_new_limit_is_left_out():
    settings = replace(SETTINGS, surplus_average=1)
    memory = Memory(set_value=10, set_at=100, confirmed_at=110, surplus_w=5000.0)
    readings = Readings(
        now=120,
        currents=(1.0,) * 3,
        limit=10,
        power_w=4140,
        power_at=105,
        charging=True,
        allowed=True,
        grid_w=2760,
        surplus=True,
    )
    _, after = step(settings, readings, memory)
    assert after.surplus_w == 5000
    _, after = step(settings, replace(readings, power_at=115), memory)
    assert after.surplus_w == 1380


# Solar headroom

BIG = Settings(has_pause=True, has_power=True, charger_max=32)


def headroom_plant(**changes):
    plant = Plant(BIG, surplus=False)
    for name, value in changes.items():
        setattr(plant, name, value)
    return plant


def test_solar_power_lets_the_charger_go_above_the_phase_limit():
    plant = headroom_plant(house_a=0, solar_a=2)
    plant.run(3600)
    assert plant.limit == 18
    assert plant.current == 16


def test_above_the_phase_limit_a_change_raises_by_two_amps_at_most():
    plant = headroom_plant(house_a=0, solar_a=10)
    plant.run(7200)
    assert plant.limit == 26
    sent = [d.set_limit for _, d in plant.log if d.set_limit is not None]
    high = [16, *(limit for limit in sent if limit > 16)]
    assert all(b - a <= 2 for a, b in itertools.pairwise(high))


def test_without_solar_power_the_phase_limit_is_the_end():
    plant = headroom_plant(house_a=0)
    plant.run(3600)
    assert plant.limit == 16


def test_a_car_that_draws_less_than_allowed_is_not_taken_for_solar_power():
    plant = headroom_plant(house_a=0, car_max=10)
    plant.run(3600)
    assert plant.limit == 16


def test_an_assumed_charger_current_gives_no_headroom():
    plant = headroom_plant(house_a=0, car_max=10)
    plant.settings = replace(BIG, has_power=False)
    plant.run(3600)
    assert plant.limit == 16


def test_an_old_power_reading_gives_no_headroom():
    plant = headroom_plant(house_a=0)
    plant.run(3600)
    # The car tapers off while its power sensor hangs.
    plant.power_stuck = True
    plant.car_max = 8
    plant.run(3600)
    assert plant.limit == 16


def test_losing_the_sun_above_the_phase_limit_is_corrected():
    plant = headroom_plant(house_a=0, solar_a=6)
    plant.run(7200)
    assert plant.limit == 22
    plant.solar_a = 0
    plant.run(40)
    assert plant.current <= 16


def test_the_chargers_maximum_is_the_end():
    plant = headroom_plant(house_a=0, solar_a=10)
    plant.settings = replace(BIG, charger_max=20)
    plant.run(7200)
    assert plant.limit == 20


def test_export_without_a_direction_never_raises_the_limit_too_far():
    """A meter that shows 4 A for an export of 4 A gives less, not more."""
    plant = headroom_plant(house_a=0, solar_a=20, unsigned=True)
    for _ in range(720):
        plant.tick()
        assert plant.current <= 16


@pytest.mark.parametrize("every", [10, 60, 120, 300, 600])
def test_slow_current_sensors_are_not_taken_for_solar_power(every):
    plant = headroom_plant(currents_every=every)
    for _ in range(1440):
        plant.tick()
        # 1 A for the house may be missed while the first reading is awaited.
        assert plant.current <= 17


# Meters and sensors with habits


def test_a_power_sensor_that_reports_changes_only_does_not_hide_the_dark():
    plant = Plant()
    plant.power_on_change = True
    plant.car_max = 10
    plant.solar_a = 15
    plant.run(1800)
    assert plant.allowed
    plant.solar_a = 0
    plant.run(1200)
    assert not plant.allowed


@pytest.mark.parametrize("exported", [8, 11, 15, 19])
def test_strong_export_on_a_meter_without_direction_resumes(exported):
    plant = Plant()
    plant.unsigned = True
    plant.connected = False
    plant.run(400)
    plant.connected = True
    plant.run(400)
    assert not plant.allowed
    plant.solar_a = plant.house_a + exported
    plant.run(1800)
    assert plant.allowed
    assert plant.commands()[-1][1] is False


def test_a_real_load_beside_export_on_other_phases_still_holds_the_pause():
    readings = Readings(
        now=1000,
        currents=(14.0, -20.0, -20.0),
        limit=6,
        connected=True,
        charging=False,
        allowed=False,
        grid_w=-6000,
        surplus=True,
    )
    memory = Memory(
        paused_surplus=True, pause_started_at=0, enough_since=0, surplus_w=6000.0
    )
    decision, after = step(SETTINGS, readings, memory)
    assert decision.pause is None
    assert after.free_since is None
