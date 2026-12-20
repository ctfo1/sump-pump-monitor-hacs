"""Base entity for Sump Pump Monitor."""
from __future__ import annotations

from homeassistant.core import callback
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, MANUFACTURER, MODEL, NAME
from .coordinator import PumpCoordinator


def hub_device_info(entry: ConfigEntry) -> DeviceInfo:
    """The integration-wide device that holds settings shared by all pumps."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name=NAME,
        manufacturer=MANUFACTURER,
        entry_type=DeviceEntryType.SERVICE,
    )


class PumpEntity(Entity):
    """An entity attached to one pump device and driven by its coordinator."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, coordinator: PumpCoordinator, unique_suffix: str, name: str) -> None:
        self.coordinator = coordinator
        self._attr_unique_id = f"{coordinator.pump_id}_{unique_suffix}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.pump_id)},
            name=coordinator.name,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            self.coordinator.add_update_listener(self._handle_coordinator_update)
        )

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()
