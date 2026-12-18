DOMAIN = "sump_pump_monitor"
NAME = "Sump Pump Monitor"
MANUFACTURER = "Sump Pump Monitor"
MODEL = "Sump Pump"
STORAGE_VERSION = 1
STORAGE_KEY = "sump_pump_monitor"

CONF_PUMPS = "pumps"
CONF_PUMP_ID = "pump_id"
CONF_NAME = "name"
CONF_POWER_SENSOR = "power_sensor"
CONF_POWER_SWITCH = "power_switch"
CONF_RUNNING_WATTS = "running_watts"
CONF_NOTIFICATION_TARGET = "notification_target"
# Legacy key retained for migration from v0.2.x.
CONF_NOTIFICATION_SERVICE = "notification_service"
CONF_MAX_RUN_SECONDS = "max_run_seconds"
CONF_HIGH_POWER_PERCENT = "high_power_percent"
CONF_USAGE_WINDOW_HOURS = "usage_window_hours"
CONF_HEAVY_CYCLING_PERCENT = "heavy_cycling_percent"
CONF_HISTORY_DAYS = "history_days"
CONF_MAX_HISTORY_CYCLES = "max_history_cycles"

# Keys that belong to an individual pump configuration.
PUMP_KEYS = (
    CONF_NAME,
    CONF_POWER_SENSOR,
    CONF_POWER_SWITCH,
    CONF_RUNNING_WATTS,
    CONF_MAX_RUN_SECONDS,
    CONF_HIGH_POWER_PERCENT,
    CONF_USAGE_WINDOW_HOURS,
    CONF_HEAVY_CYCLING_PERCENT,
)

DEFAULT_RUNNING_WATTS = 50.0
DEFAULT_HIGH_POWER_PERCENT = 20.0
DEFAULT_USAGE_WINDOW_HOURS = 6.0
DEFAULT_HEAVY_CYCLING_PERCENT = 50.0
DEFAULT_HISTORY_DAYS = 90
DEFAULT_MAX_HISTORY_CYCLES = 2000
DEFAULT_NOTIFICATION_TARGET = ""
DEFAULT_MAX_RUN_SECONDS = 120.0

# Fixed behaviour.
OUTAGE_GRACE_SECONDS = 60
# Power samples taken this soon after a run starts are treated as motor
# inrush and are excluded from the high-power comparison and cycle average.
INRUSH_GRACE_SECONDS = 5.0
MAX_RUN_SAMPLES = 300
BASELINE_CYCLES = 20
MIN_BASELINE_CYCLES = 10
# Delay used to coalesce storage writes.
SAVE_DELAY_SECONDS = 10
# How often time-based entities (run duration, rolling windows) refresh.
REFRESH_INTERVAL_SECONDS = 15

EVENT_CYCLE_COMPLETED = "sump_pump_monitor_cycle_completed"

PLATFORMS = ["sensor", "binary_sensor", "number", "select", "button", "switch"]
