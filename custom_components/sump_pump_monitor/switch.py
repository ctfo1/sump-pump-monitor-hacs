from __future__ import annotations

import logging

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.exceptions import HomeAssistantError

from .const import CONF_POWER_SWITCH, DOMAIN
from .entity import PumpEntity
from .util import own_entity_ids

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the per-pump power-monitor controls."""
    coordinators = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            PowerMonitorControlSwitch(coordinator)
            for coordinator in coordinators.values()
            if coordinator.data.get(CONF_POWER_SWITCH)
        ]
    )


class PowerMonitorControlSwitch(PumpEntity, SwitchEntity):
    """Expose the configured smart-plug switch as a control on the pump device."""

    _attr_icon = "mdi:power"

    def __init__(self, coordinator):
        super().__init__(coordinator, "power_monitor_control", "Power Monitor Control")

    @property
    def available(self) -> bool:
        """Remain visible, but unavailable, if the configured switch is offline."""
        entity_id = self.coordinator.power_switch
        if not entity_id:
            return False
        state = self.hass.states.get(entity_id)
        return bool(
            state
            and state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE)
        )

    @property
    def is_on(self) -> bool | None:
        """Return the live state of the configured switch."""
        entity_id = self.coordinator.power_switch
        state = self.hass.states.get(entity_id) if entity_id else None
        if not state or state.state in (STATE_UNKNOWN, STATE_UNAVAILABLE):
            return None
        return state.state == STATE_ON

    async def async_turn_on(self, **kwargs) -> None:
        await self._async_set_switch("turn_on")

    async def async_turn_off(self, **kwargs) -> None:
        await self._async_set_switch("turn_off")

    async def _async_set_switch(self, service: str) -> None:
        """Forward a user command to the switch entity selected in pump config."""
        entity_id = self.coordinator.power_switch
        if not entity_id:
            return
        if entity_id in own_entity_ids(self.hass):
            raise HomeAssistantError(
                f"{entity_id} is provided by Sump Pump Monitor and cannot be controlled by it"
            )
        try:
            await self.hass.services.async_call(
                "switch",
                service,
                {"entity_id": entity_id},
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.error(
                "Unable to %s configured power monitor switch %s for %s",
                service,
                entity_id,
                self.coordinator.name,
            )
            raise HomeAssistantError(
                f"Unable to {service.replace('_', ' ')} {entity_id}: {err}"
            ) from err
