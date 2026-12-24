"""Tests of the guard against a pause that reads as unplugging."""

import pytest
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir

from custom_components.ev_opticharge import const
from tests.home import PAUSE, SOC, STATUS, WITH_PAUSE, WITH_SOC, WITH_STATUS, Home

ISSUE = "states_incomplete_{}"


@pytest.fixture
async def home(hass, freezer):
    freezer.move_to("2026-01-15 12:00:00+00:00")
    home = Home(hass, freezer)
    await home.mock_services()
    home.set(SOC, 85)  # above the target, so charging is paused at once
    return home


class Charger:
    """A charger that answers a pause and a resume with states of its own."""

    def __init__(self, home, paused="suspended", resumed="charging"):
        self.home = home
        self.paused = paused
        self.resumed = resumed
        self._seen = (0, 0)

    def answer(self):
        """Follow the commands sent since the last call."""
        pauses, resumes = len(self.home.pause_calls), len(self.home.resume_calls)
        if pauses > self._seen[0]:
            self.home.set(PAUSE, "off")
            self.home.set(STATUS, self.paused)
        elif resumes > self._seen[1]:
            self.home.set(PAUSE, "on")
            self.home.set(STATUS, self.resumed)
        self._seen = (pauses, resumes)

    async def run(self, seconds):
        """Let time pass with the charger answering after each tick."""
        for _ in range(seconds // 10):
            self.answer()
            await self.home.advance(10)


def issue(hass, entry):
    return ir.async_get(hass).async_get_issue(
        const.DOMAIN, ISSUE.format(entry.entry_id)
    )


def learned(entry):
    return entry.runtime_data.learned_states


def incomplete_events(home):
    return [data for data in home.event_data if data["type"] == "states_incomplete"]


async def test_a_state_that_follows_each_pause_is_learned(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    charger = Charger(home)

    await charger.run(1800)

    assert len(home.resume_calls) <= 2
    assert hass.states.get(PAUSE).state == "off"
    assert hass.states.get("sensor.ev_opticharge_status").state == "paused_target"
    assert learned(entry) == ("suspended",)
    assert incomplete_events(home) == [
        {"type": "states_incomplete", "entry_id": entry.entry_id, "state": "suspended"}
    ]
    found = issue(hass, entry)
    assert found is not None
    assert found.translation_key == "states_incomplete"
    assert found.translation_placeholders == {"state": "suspended"}
    assert found.severity is ir.IssueSeverity.WARNING
    assert found.is_fixable is False


async def test_a_real_unplug_still_ends_the_pause(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    await home.advance(10)
    assert len(home.pause_calls) == 1
    home.set(PAUSE, "off")
    home.set(STATUS, "connected")
    await home.advance(600)

    home.set(STATUS, "available")
    await home.advance(30)

    assert len(home.resume_calls) == 1
    assert learned(entry) == ()
    assert incomplete_events(home) == []
    assert issue(hass, entry) is None


async def test_old_doubts_do_not_count(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    charger = Charger(home)
    while len(home.resume_calls) < 2:
        await charger.run(10)
    # The charger stays off for a long while before it follows the resume.
    await home.advance(1860)

    # One more round: the third time the state follows a pause.
    pauses = len(home.pause_calls)
    while len(home.pause_calls) == pauses:
        await charger.run(10)
    await charger.run(20)

    assert hass.states.get(STATUS).state == "charging"  # the pause was ended again
    assert learned(entry) == ()


async def test_an_unavailable_sensor_is_never_learned(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    charger = Charger(home, paused="unavailable")

    await charger.run(1800)

    assert learned(entry) == ()
    assert issue(hass, entry) is None


async def test_what_was_learned_survives_a_restart(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    charger = Charger(home)
    await charger.run(1800)
    assert learned(entry) == ("suspended",)
    resumes = len(home.resume_calls)

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await charger.run(300)

    assert learned(entry) == ("suspended",)
    assert len(home.resume_calls) == resumes
    assert len(incomplete_events(home)) == 1
    assert issue(hass, entry) is not None


async def test_adding_the_state_to_the_list_settles_it(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    charger = Charger(home)
    await charger.run(1800)
    assert issue(hass, entry) is not None

    hass.config_entries.async_update_entry(
        entry,
        options={
            **entry.options,
            const.CONF_CONNECTED_STATES: ["connected", "suspended"],
        },
    )
    await hass.async_block_till_done()

    assert learned(entry) == ()
    assert issue(hass, entry) is None
    assert hass.states.get("sensor.ev_opticharge_status").state == "paused_target"


async def test_a_restart_in_between_costs_at_most_one_more_round(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    charger = Charger(home)
    while len(home.resume_calls) < 2:
        await charger.run(10)

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await charger.run(1200)

    assert len(home.resume_calls) <= 3
    assert learned(entry) == ("suspended",)


async def test_removing_the_entry_removes_the_issue(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    await Charger(home).run(1800)
    assert issue(hass, entry) is not None

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    assert issue(hass, entry) is None


async def test_the_issue_is_raised_again_after_a_restart(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    await Charger(home).run(1800)
    # Home Assistant keeps such an issue only until it restarts.
    ir.async_delete_issue(hass, const.DOMAIN, ISSUE.format(entry.entry_id))
    assert issue(hass, entry) is None

    assert await hass.config_entries.async_unload(entry.entry_id)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    found = issue(hass, entry)
    assert found is not None
    assert found.translation_placeholders == {"state": "suspended"}
    assert len(incomplete_events(home)) == 1


async def test_unplugging_long_after_the_pause_is_never_learned(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    await home.advance(10)
    home.set(PAUSE, "off")
    home.set(STATUS, "connected")
    await home.advance(600)

    # A loose plug: out and in three times, with the pause still in place.
    for _ in range(3):
        home.set(STATUS, "available")
        await home.advance(10)
        home.set(STATUS, "connected")
        await home.advance(10)

    assert learned(entry) == ()
    assert issue(hass, entry) is None


async def test_saving_the_options_forgets_what_was_learned(hass, home):
    entry = await home.setup(WITH_STATUS, WITH_PAUSE, WITH_SOC)
    await Charger(home).run(1800)
    assert learned(entry) == ("suspended",)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    while result["type"] is FlowResultType.FORM:
        chosen = {
            key.schema: key.description["suggested_value"]
            for key in result["data_schema"].schema
            if key.description and "suggested_value" in key.description
        }
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], chosen
        )
    await hass.async_block_till_done()

    assert learned(entry) == ()
    assert issue(hass, entry) is None
