"""Constants of EV OptiCharge."""

from datetime import time

DOMAIN = "ev_opticharge"
TITLE = "EV OptiCharge"

CONF_CURRENT_SENSORS = "current_sensors"
CONF_VOLTAGE_SENSORS = "voltage_sensors"
CONF_LIMIT_ENTITY = "limit_entity"
CONF_PHASE_LIMIT = "phase_limit"
CONF_CHARGER_MIN = "charger_min"
CONF_CHARGER_MAX = "charger_max"
CONF_POWER_SENSOR = "power_sensor"
CONF_STATUS_SENSOR = "status_sensor"
CONF_CONNECTED_STATES = "connected_states"
CONF_CHARGING_STATES = "charging_states"
CONF_OFFLINE_STATES = "offline_states"
CONF_PAUSE_SWITCH = "pause_switch"
CONF_SOC_SENSOR = "soc_sensor"
CONF_SOC_ESTIMATE_SENSOR = "soc_estimate_sensor"
CONF_CAR_STATE_SENSOR = "car_state_sensor"
CONF_CAR_CHARGING_STATES = "car_charging_states"
CONF_MIN_PAUSE = "min_pause"
CONF_GRID_POWER_SENSOR = "grid_power_sensor"
CONF_GRID_EXPORT_SENSOR = "grid_export_sensor"
CONF_GRID_INVERTED = "grid_inverted"
CONF_SURPLUS_PHASES = "surplus_phases"

MAX_PHASES = 3

DEFAULT_PHASE_LIMIT = 16
# Used when the limit entity does not tell a usable range.
DEFAULT_CHARGER_MIN = 6
DEFAULT_CHARGER_MAX = 16
# In minutes.
DEFAULT_MIN_PAUSE = 10
LOWEST_MIN_PAUSE = 3
HIGHEST_MIN_PAUSE = 60

EVENT = f"{DOMAIN}_event"

DEFAULT_TARGET_SOC = 80
MIN_TARGET_SOC = 10
MAX_TARGET_SOC = 100
# In kilowatts; the most a three-phase car takes at 16 A.
MAX_GRID_ASSIST = 11

DEFAULT_WINDOW_START = time(22)
DEFAULT_WINDOW_END = time(6)
