from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)

from .const import DOMAIN
from .entity import PumpEntity

BINARY_SENSORS = (
    # unique-id suffix, name, device class, coordinator value key
    ("pump_running", "Running", BinarySensorDeviceClass.RUNNING, "running"),
    ("power_monitor_unavailable", "Power Monitor Unavailable",
     BinarySensorDeviceClass.PROBLEM, "power_monitor_unavailable"),
    ("power_monitor_switched_off", "Power Monitor Switched Off",
     BinarySensorDeviceClass.PROBLEM, "power_monitor_switched_off"),
    ("running_too_long", "Running Too Long",
     BinarySensorDeviceClass.PROBLEM, "running_too_long"),
    ("high_power_draw", "High Power Draw",
     BinarySensorDeviceClass.PROBLEM, "high_power_draw"),
    ("heavy_cycling", "Heavy Cycling", BinarySensorDeviceClass.PROBLEM, "heavy_cycling"),
)


async def async_setup_entry(hass, entry, async_add_entities):
    coordinators = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        PumpBinary(coordinator, *definition)
        for coordinator in coordinators.values()
        for definition in BINARY_SENSORS
    )


class PumpBinary(PumpEntity, BinarySensorEntity):
    """Simple binary sensor backed by the pump coordinator."""

    def __init__(self, coordinator, key, name, device_class, state_key):
        super().__init__(coordinator, key, name)
        self.state_key = state_key
        self._attr_device_class = device_class

    @property
    def is_on(self) -> bool:
        return bool(self.coordinator.get_entity_value(self.state_key))
