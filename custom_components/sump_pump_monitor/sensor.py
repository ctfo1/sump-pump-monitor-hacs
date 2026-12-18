from __future__ import annotations

from datetime import datetime, timezone

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfPower, UnitOfTime

from .const import DOMAIN
from .entity import PumpEntity

SENSORS = (
    # unique-id suffix, name, unit, coordinator value key, device class
    ("pump_power", "Power", UnitOfPower.WATT, "power", SensorDeviceClass.POWER),
    ("current_run_duration", "Current Run Duration", UnitOfTime.SECONDS,
     "current_run_duration", None),
    ("last_cycle_duration", "Last Cycle Duration", UnitOfTime.SECONDS,
     "last_cycle_duration", None),
    ("average_cycle_duration", "Average Cycle Duration", UnitOfTime.SECONDS,
     "average_cycle_duration", None),
    ("last_cycle_average_power", "Last Cycle Average Power", UnitOfPower.WATT,
     "last_cycle_average_power", SensorDeviceClass.POWER),
    ("last_cycle_peak_power", "Last Cycle Peak Power", UnitOfPower.WATT,
     "last_cycle_peak_power", SensorDeviceClass.POWER),
    ("historical_average_power", "Historical Average Power", UnitOfPower.WATT,
     "historical_average_power", SensorDeviceClass.POWER),
    ("cycles_24_hours", "Cycles — 24 Hours", None, "cycles_24_hours", None),
    ("runtime_24_hours", "Runtime — 24 Hours", UnitOfTime.SECONDS,
     "runtime_24_hours", None),
    ("last_cycle_start", "Last Cycle Start", None, "last_cycle_start",
     SensorDeviceClass.TIMESTAMP),
    ("last_cycle_end", "Last Cycle End", None, "last_cycle_end",
     SensorDeviceClass.TIMESTAMP),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinators = hass.data[DOMAIN][entry.entry_id]
    entities = []
    for coordinator in coordinators.values():
        entities.extend(PumpSensor(coordinator, *definition) for definition in SENSORS)
        entities.append(PumpCycleHistorySensor(coordinator))
    async_add_entities(entities)


class PumpSensor(PumpEntity, SensorEntity):
    """Simple read-only sensor backed by the pump coordinator."""

    def __init__(self, coordinator, key, name, unit, state_key, device_class=None):
        super().__init__(coordinator, key, name)
        self.state_key = state_key
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class

    @property
    def available(self) -> bool:
        # Only the direct pump-power sensor follows source availability.
        if self.state_key == "power":
            return self.coordinator.sensor_available
        return True

    @property
    def native_value(self):
        value = self.coordinator.get_entity_value(self.state_key)
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            if self._attr_native_unit_of_measurement == UnitOfTime.SECONDS:
                return round(value)
            return value
        if isinstance(value, datetime):
            return value
        return None


class PumpCycleHistorySensor(PumpEntity, SensorEntity):
    """Summary of retained cycle history.

    The complete history is intentionally kept in the coordinator's persistent
    storage rather than exposed as a large sensor state/attribute. A completed
    cycle is also emitted as a Home Assistant event by the coordinator.
    """

    _attr_icon = "mdi:history"

    def __init__(self, coordinator):
        super().__init__(coordinator, "cycle_history", "Cycle History")

    @property
    def native_value(self):
        """Number of cycles currently retained by the integration."""
        return len(self.coordinator.history)

    @property
    def extra_state_attributes(self):
        """Expose only a compact latest-cycle summary.

        The full retained history is intentionally not duplicated into entity
        attributes. It remains in persistent integration storage and each new
        cycle is emitted as EVENT_CYCLE_COMPLETED.
        """
        history = self.coordinator.history
        latest = history[-1] if history else None
        if not latest:
            return {
                "retained_cycles": 0,
                "history_days": self.coordinator.history_days,
                "max_history_cycles": self.coordinator.max_history_cycles,
            }

        def iso(value):
            if value is None:
                return None
            return datetime.fromtimestamp(
                float(value), timezone.utc
            ).astimezone().isoformat(timespec="seconds")

        return {
            "retained_cycles": len(history),
            "history_days": self.coordinator.history_days,
            "max_history_cycles": self.coordinator.max_history_cycles,
            "last_cycle_start": iso(latest.get("start")),
            "last_cycle_end": iso(latest.get("end")),
            "last_cycle_duration": (
                round(float(latest["duration"]))
                if latest.get("duration") is not None else None
            ),
            "last_cycle_average_power": (
                round(float(latest["average_power"]), 1)
                if latest.get("average_power") is not None else None
            ),
            "last_cycle_peak_power": (
                round(float(latest["peak_power"]), 1)
                if latest.get("peak_power") is not None else None
            ),
        }
