from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .entity import hub_device_info
from .util import async_send_test_notification


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([TestNotificationButton(entry)])


class TestNotificationButton(ButtonEntity):
    """Send a test notification to the integration-wide notification target."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:bell-check-outline"
    _attr_name = "Test Notification"

    def __init__(self, entry: ConfigEntry) -> None:
        self._entry = entry
        # Pump entities use "<pump_id>_<suffix>"; this one belongs to the entry.
        self._attr_unique_id = f"{entry.entry_id}_notification_test"
        self._attr_device_info = hub_device_info(entry)

    async def async_press(self) -> None:
        if not await async_send_test_notification(self.hass, self._entry):
            raise HomeAssistantError(
                "Test notification failed: check the notification target in the "
                "integration options and the Home Assistant log"
            )
