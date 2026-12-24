"""A simulated home for tests that go through Home Assistant."""

from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.ev_opticharge import const

PHASES = ["sensor.phase_1_current", "sensor.phase_2_current"]
LIMIT = "number.charger_limit"
POWER = "sensor.charger_power"
STATUS = "sensor.charger_status"
PAUSE = "switch.charger_charging"
SOC = "sensor.car_soc"
SOC_ESTIMATE = "sensor.car_soc_estimate"
CAR_STATE = "sensor.car_state"

REQUIRED = {
    const.CONF_CURRENT_SENSORS: PHASES,
    const.CONF_LIMIT_ENTITY: LIMIT,
    const.CONF_PHASE_LIMIT: 16,
    const.CONF_CHARGER_MIN: 6,
    const.CONF_CHARGER_MAX: 16,
}
WITH_STATUS = {
    const.CONF_STATUS_SENSOR: STATUS,
    const.CONF_CONNECTED_STATES: ["connected"],
    const.CONF_CHARGING_STATES: ["charging"],
}
WITH_PAUSE = {const.CONF_PAUSE_SWITCH: PAUSE}
WITH_POWER = {const.CONF_POWER_SENSOR: POWER}
WITH_SOC = {const.CONF_SOC_SENSOR: SOC}
TICK = 10


class Home:
    """The source entities, the calls made to them and the passing time."""

    def __init__(self, hass, freezer):
        self.hass = hass
        self.freezer = freezer
        self.limit_calls = []
        self.pause_calls = []
        self.resume_calls = []
        self._events = async_capture_events(hass, "ev_opticharge_event")
        self.currents(3, 3)
        self.set(LIMIT, 16)
        self.set(STATUS, "charging")
        self.set(PAUSE, "on")

    async def mock_services(self):
        """Record the calls that would reach the charger."""
        # Loaded first, as they would replace the mocks when an entry needs them.
        for domain in ("number", "switch"):
            assert await async_setup_component(self.hass, domain, {})
        self.limit_calls = async_mock_service(self.hass, "number", "set_value")
        self.pause_calls = async_mock_service(self.hass, "switch", "turn_off")
        self.resume_calls = async_mock_service(self.hass, "switch", "turn_on")

    def set(self, entity_id, value, unit=None):
        """Report a state."""
        attributes = {"unit_of_measurement": unit} if unit else {}
        self.hass.states.async_set(entity_id, str(value), attributes)

    def currents(self, *values):
        """Report the phase currents."""
        for entity_id, value in zip(PHASES, values, strict=False):
            self.set(entity_id, value, "A")

    async def setup(self, *options, entry_id=None):
        """Set up an entry with the required and the given options."""
        merged = dict(REQUIRED)
        for extra in options:
            merged |= extra
        entry = MockConfigEntry(
            domain=const.DOMAIN,
            title=const.TITLE,
            options=merged,
            unique_id=merged[const.CONF_LIMIT_ENTITY],
            entry_id=entry_id,
        )
        entry.add_to_hass(self.hass)
        assert await self.hass.config_entries.async_setup(entry.entry_id)
        await self.hass.async_block_till_done()
        return entry

    async def advance(self, seconds, **reports):
        """Let time pass tick by tick, with sensors that report at each tick."""
        for _ in range(seconds // TICK):
            self.freezer.tick(TICK)
            for entity_id, value in reports.items():
                self.set(entity_id.replace("__", "."), value)
            async_fire_time_changed(self.hass)
            await self.hass.async_block_till_done()

    @property
    def limits(self):
        """Return the limits sent to the charger."""
        assert all(call.data["entity_id"] == LIMIT for call in self.limit_calls)
        return [call.data["value"] for call in self.limit_calls]

    @property
    def events(self):
        """Return the types of the events fired."""
        return [event.data["type"] for event in self._events]

    @property
    def event_data(self):
        """Return the data of the events fired."""
        return [dict(event.data) for event in self._events]
