from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .entity import PumpEntity


async def async_setup_entry(hass, entry, async_add_entities):
    coordinators = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [TestNotificationButton(coordinator) for coordinator in coordinators.values()]
    )


class TestNotificationButton(PumpEntity, ButtonEntity):
    """Send a test notification using the configured target."""

    _attr_icon = "mdi:bell-check-outline"

    def __init__(self, coordinator):
        super().__init__(coordinator, "test_notification", "Test Notification")

    async def async_press(self) -> None:
        if not await self.coordinator.async_send_test_notification():
            raise HomeAssistantError(
                "Test notification failed: check the notification target in the "
                "integration options and the Home Assistant log"
            )
