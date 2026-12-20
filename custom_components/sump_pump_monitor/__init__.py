from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.storage import Store

from .const import DOMAIN, PLATFORMS, STORAGE_KEY, STORAGE_VERSION
from .coordinator import PumpCoordinator
from .services import async_setup_services
from .util import get_pumps, migrate_entry_data

# Preload platform modules while the integration is imported.
# Home Assistant may otherwise import platform modules from the event loop during
# config-entry forwarding, which can trigger blocking import warnings on newer HA/Python versions.
from . import binary_sensor as _binary_sensor  # noqa: F401
from . import button as _button  # noqa: F401
from . import number as _number  # noqa: F401
from . import select as _select  # noqa: F401
from . import sensor as _sensor  # noqa: F401
from . import switch as _switch  # noqa: F401

_LOGGER = logging.getLogger(__name__)

CURRENT_ENTRY_VERSION = 4

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

__all__ = ["get_pumps"]


def _pump_store(hass: HomeAssistant, entry_id: str, pump_id: str) -> Store:
    return Store(hass, STORAGE_VERSION, f"{STORAGE_KEY}_{entry_id}_{pump_id}")


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    hass.data.setdefault(DOMAIN, {})
    async_setup_services(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate config entries created by earlier releases."""
    if entry.version > CURRENT_ENTRY_VERSION:
        # Downgraded from a newer release; refuse rather than corrupt data.
        return False
    if entry.version == CURRENT_ENTRY_VERSION:
        return True

    _LOGGER.info(
        "Migrating Sump Pump Monitor entry from version %s to %s",
        entry.version,
        CURRENT_ENTRY_VERSION,
    )
    data, options = migrate_entry_data(dict(entry.data), dict(entry.options))
    hass.config_entries.async_update_entry(
        entry, data=data, options=options, version=CURRENT_ENTRY_VERSION
    )
    return True


async def _async_remove_stale_pumps(
    hass: HomeAssistant, entry: ConfigEntry, pump_ids: set[str]
) -> None:
    """Remove devices, entities and storage left behind by removed pumps."""
    device_registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        stale_ids = [
            identifier
            for domain, identifier in device.identifiers
            if domain == DOMAIN
            and identifier not in pump_ids
            and identifier != entry.entry_id
        ]
        if not stale_ids:
            continue
        device_registry.async_update_device(
            device.id, remove_config_entry_id=entry.entry_id
        )
        for pump_id in stale_ids:
            await _pump_store(hass, entry.entry_id, pump_id).async_remove()


# Per-pump unique-ID suffixes of entities that earlier releases created and
# this one no longer does; their registry entries are removed on setup.
# "_test_notification" moved to the integration-wide device in 0.6.1.
RETIRED_ENTITY_SUFFIXES = ("_cycle_history", "_test_notification")


def _remove_retired_entities(
    hass: HomeAssistant, entry: ConfigEntry, pump_ids: set[str]
) -> None:
    retired = {f"{pump_id}{suffix}" for pump_id in pump_ids for suffix in RETIRED_ENTITY_SUFFIXES}
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.unique_id in retired:
            registry.async_remove(entity.entity_id)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    pumps = get_pumps(entry)
    await _async_remove_stale_pumps(hass, entry, set(pumps))
    _remove_retired_entities(hass, entry, set(pumps))

    coordinators: dict[str, PumpCoordinator] = {}
    try:
        for pump_id, pump in pumps.items():
            coordinator = PumpCoordinator(
                hass, entry, pump_id, pump, _pump_store(hass, entry.entry_id, pump_id)
            )
            await coordinator.async_setup()
            coordinators[pump_id] = coordinator
    except Exception:
        for coordinator in coordinators.values():
            await coordinator.async_unload()
        raise

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinators
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if not unloaded:
        return False
    coordinators = hass.data.get(DOMAIN, {}).pop(entry.entry_id, {})
    for coordinator in coordinators.values():
        await coordinator.async_unload()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Delete persisted cycle history when the integration is removed."""
    for pump_id in get_pumps(entry):
        await _pump_store(hass, entry.entry_id, pump_id).async_remove()


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: ConfigEntry, device: dr.DeviceEntry
) -> bool:
    """Allow deleting a device only when it no longer belongs to a configured pump."""
    keep = {*get_pumps(entry), entry.entry_id}
    return not any(
        domain == DOMAIN and identifier in keep
        for domain, identifier in device.identifiers
    )
