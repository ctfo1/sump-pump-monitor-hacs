"""Actions provided by Sump Pump Monitor."""
from __future__ import annotations

from datetime import datetime

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.util import dt as dt_util

from .const import DOMAIN

SERVICE_GET_CYCLE_HISTORY = "get_cycle_history"
ATTR_DEVICE_ID = "device_id"
ATTR_START = "start"
ATTR_END = "end"
ATTR_LIMIT = "limit"

GET_CYCLE_HISTORY_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional(ATTR_START): cv.datetime,
        vol.Optional(ATTR_END): cv.datetime,
        vol.Optional(ATTR_LIMIT): vol.All(vol.Coerce(int), vol.Range(min=1)),
    }
)


def _aware(value: datetime | None) -> datetime | None:
    """Treat a time without a time zone as Home Assistant local time."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=dt_util.get_default_time_zone())


def _coordinators(hass: HomeAssistant):
    for coordinators in hass.data.get(DOMAIN, {}).values():
        yield from coordinators.values()


async def _async_get_cycle_history(call: ServiceCall) -> ServiceResponse:
    hass = call.hass
    start = _aware(call.data.get(ATTR_START))
    end = _aware(call.data.get(ATTR_END))
    if start and end and start > end:
        raise ServiceValidationError("start must be before end")
    limit = call.data.get(ATTR_LIMIT)

    coordinators = list(_coordinators(hass))
    device_ids = call.data.get(ATTR_DEVICE_ID)
    if device_ids:
        registry = dr.async_get(hass)
        pump_ids = set()
        for device_id in device_ids:
            device = registry.async_get(device_id)
            ids = {i for d, i in device.identifiers if d == DOMAIN} if device else set()
            if not ids:
                raise ServiceValidationError(f"{device_id} is not a Sump Pump Monitor pump")
            pump_ids |= ids
        coordinators = [c for c in coordinators if c.pump_id in pump_ids]

    return {
        "pumps": [
            {
                "pump_id": coordinator.pump_id,
                "name": coordinator.name,
                "device_id": coordinator.device_id,
                "cycles": coordinator.cycle_records(start, end, limit),
            }
            for coordinator in coordinators
        ]
    }


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_CYCLE_HISTORY,
        _async_get_cycle_history,
        schema=GET_CYCLE_HISTORY_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
