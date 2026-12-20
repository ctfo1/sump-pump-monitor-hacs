"""Diagnostics download, including the full stored cycle history."""
from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import CONF_NOTIFICATION_TARGET, DOMAIN
from .coordinator import PumpCoordinator

TO_REDACT = {CONF_NOTIFICATION_TARGET}


def _pump_diagnostics(coordinator: PumpCoordinator) -> dict[str, Any]:
    state = {key: value for key, value in coordinator.state.items() if key != "history"}
    return {
        "pump_id": coordinator.pump_id,
        "name": coordinator.name,
        "config": dict(coordinator.data),
        "state": state,
        "cycle_count": len(coordinator.history),
        "cycles": coordinator.cycle_records(),
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    coordinators = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "pumps": [_pump_diagnostics(c) for c in coordinators.values()],
    }


async def async_get_device_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry, device: dr.DeviceEntry
) -> dict[str, Any]:
    if (DOMAIN, entry.entry_id) in device.identifiers:
        # The integration-wide device: same as the integration's own download.
        return await async_get_config_entry_diagnostics(hass, entry)
    coordinators = hass.data.get(DOMAIN, {}).get(entry.entry_id, {})
    for domain, pump_id in device.identifiers:
        if domain == DOMAIN and pump_id in coordinators:
            return _pump_diagnostics(coordinators[pump_id])
    return {}
