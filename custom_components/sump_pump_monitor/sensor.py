from __future__ import annotations

from datetime import datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfPower, UnitOfTime

from .const import DOMAIN
from .entity import PumpEntity

M = SensorStateClass.MEASUREMENT

SENSORS = (
    # unique-id suffix, name, unit, coordinator value key, device class, state class
    ("pump_power", "Power", UnitOfPower.WATT, "power", SensorDeviceClass.POWER, M),
    ("current_run_duration", "Current Run Duration", UnitOfTime.SECONDS,
     "current_run_duration", None, M),
    ("last_cycle_duration", "Last Cycle Duration", UnitOfTime.SECONDS,
     "last_cycle_duration", None, M),
    ("average_cycle_duration", "Average Cycle Duration", UnitOfTime.SECONDS,
     "average_cycle_duration", None, M),
    ("last_cycle_average_power", "Last Cycle Average Power", UnitOfPower.WATT,
     "last_cycle_average_power", SensorDeviceClass.POWER, M),
    ("last_cycle_peak_power", "Last Cycle Peak Power", UnitOfPower.WATT,
     "last_cycle_peak_power", SensorDeviceClass.POWER, M),
    ("historical_average_power", "Historical Average Power", UnitOfPower.WATT,
     "historical_average_power", SensorDeviceClass.POWER, M),
    ("cycles_24_hours", "Cycles — 24 Hours", None, "cycles_24_hours", None, M),
    ("runtime_24_hours", "Runtime — 24 Hours", UnitOfTime.SECONDS,
     "runtime_24_hours", None, M),
    # Lifetime count of pump starts; long-term statistics give cycles per
    # hour/day/month from its change.
    ("total_cycles", "Total Cycles", None, "total_cycles", None,
     SensorStateClass.TOTAL_INCREASING),
    ("last_cycle_start", "Last Cycle Start", None, "last_cycle_start",
     SensorDeviceClass.TIMESTAMP, None),
    ("last_cycle_end", "Last Cycle End", None, "last_cycle_end",
     SensorDeviceClass.TIMESTAMP, None),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinators = hass.data[DOMAIN][entry.entry_id]
    entities = []
    for coordinator in coordinators.values():
        entities.extend(PumpSensor(coordinator, *definition) for definition in SENSORS)
    async_add_entities(entities)


class PumpSensor(PumpEntity, SensorEntity):
    """Simple read-only sensor backed by the pump coordinator."""

    def __init__(
        self, coordinator, key, name, unit, state_key, device_class=None, state_class=None
    ):
        super().__init__(coordinator, key, name)
        self.state_key = state_key
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = state_class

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
