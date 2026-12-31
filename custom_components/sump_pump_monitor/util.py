"""Shared helpers for the Sump Pump Monitor integration."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any
import uuid

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .const import (
    CONF_HISTORY_DAYS,
    CONF_MAX_HISTORY_CYCLES,
    CONF_NOTIFICATION_TARGET,
    CONF_POWER_SENSOR,
    CONF_PUMPS,
    DEFAULT_HISTORY_DAYS,
    DEFAULT_MAX_HISTORY_CYCLES,
    DOMAIN,
    PUMP_KEYS,
)

_LOGGER = logging.getLogger(__name__)

NOTIFY_DOMAIN = "notify"
# Services on the notify domain that are not notification targets themselves.
_NON_TARGET_NOTIFY_SERVICES = {"send_message", "persistent_notification"}


def get_pumps(entry: ConfigEntry) -> dict[str, dict]:
    """Return configured pumps, preferring updated options."""
    pumps = entry.options.get(CONF_PUMPS)
    if pumps is None:
        pumps = entry.data.get(CONF_PUMPS, {})
    return {pump_id: dict(pump) for pump_id, pump in pumps.items()}


def get_notification_target(entry: ConfigEntry) -> str:
    """Return the configured notification target."""
    for source in (entry.options, entry.data):
        if CONF_NOTIFICATION_TARGET in source:
            return str(source.get(CONF_NOTIFICATION_TARGET) or "").strip()
    return ""


def get_general_option(entry: ConfigEntry, key: str, default: int) -> int:
    """Return an integration-wide integer option."""
    return int(entry.options.get(key, entry.data.get(key, default)))


def normalize_notify_target(target: str) -> str:
    """Return a target in ``notify.<object_id>`` form."""
    target = str(target or "").strip()
    if target and not target.startswith(f"{NOTIFY_DOMAIN}."):
        target = f"{NOTIFY_DOMAIN}.{target}"
    return target


def notification_target_options(hass: HomeAssistant, current: str = "") -> list[str]:
    """List notify entities and legacy notify services usable as a target."""
    options = set(hass.states.async_entity_ids(NOTIFY_DOMAIN))
    for service in hass.services.async_services_for_domain(NOTIFY_DOMAIN):
        if service not in _NON_TARGET_NOTIFY_SERVICES:
            options.add(f"{NOTIFY_DOMAIN}.{service}")
    if current:
        options.add(normalize_notify_target(current))
    return sorted(options)


async def async_send_notification(
    hass: HomeAssistant, target: str, title: str, message: str
) -> bool:
    """Send a notification to a notify entity or a legacy notify service.

    Mobile-app push notifications are still provided as legacy
    ``notify.<service>`` actions rather than notify entities, so both forms are
    supported. A notify entity is preferred when both exist with the same name.
    """
    target = normalize_notify_target(target)
    if not target:
        return False
    service = target.split(".", 1)[1]
    try:
        if hass.states.get(target) is not None:
            await hass.services.async_call(
                NOTIFY_DOMAIN,
                "send_message",
                {"message": message, "title": title},
                target={"entity_id": target},
                blocking=True,
            )
        elif hass.services.has_service(NOTIFY_DOMAIN, service):
            await hass.services.async_call(
                NOTIFY_DOMAIN,
                service,
                {"message": message, "title": title},
                blocking=True,
            )
        else:
            _LOGGER.warning(
                "Notification target %s is neither a notify entity nor a notify action",
                target,
            )
            return False
    except Exception:  # noqa: BLE001 - never let a notification failure break monitoring
        _LOGGER.exception("Failed to send notification to %s", target)
        return False
    return True


def _iso(value) -> str | None:
    if value is None:
        return None
    return (
        datetime.fromtimestamp(float(value), timezone.utc)
        .astimezone()
        .isoformat(timespec="seconds")
    )


def _rounded(value, digits: int | None = None):
    if value is None:
        return None
    return round(float(value), digits) if digits else round(float(value))


def format_cycle(record: dict) -> dict:
    """Format one stored cycle with local ISO timestamps and rounded values."""
    return {
        "start": _iso(record.get("start")),
        "end": _iso(record.get("end")),
        "duration": _rounded(record.get("duration")),
        "average_power": _rounded(record.get("average_power"), 1),
        "peak_power": _rounded(record.get("peak_power"), 1),
    }


def own_entity_ids(hass: HomeAssistant) -> set[str]:
    """Return entity IDs created by this integration."""
    registry = er.async_get(hass)
    return {
        entry.entity_id
        for entry in registry.entities.values()
        if entry.platform == DOMAIN
    }


def _clean_pump(pump: dict) -> dict:
    cleaned = {key: pump[key] for key in PUMP_KEYS if pump.get(key) not in (None, "")}
    return cleaned


# Key used by config-entry versions 1-3; only read when migrating them.
_LEGACY_NOTIFICATION_SERVICE = "notification_service"


def migrate_entry_data(
    data: dict[str, Any], options: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Convert config entry data/options from any earlier version to version 4."""
    data = dict(data)
    options = dict(options)

    # Version 1 stored a single pump directly in the entry data.
    if CONF_PUMPS not in data and CONF_POWER_SENSOR in data:
        data = {
            CONF_PUMPS: {uuid.uuid4().hex: dict(data)},
            _LEGACY_NOTIFICATION_SERVICE: data.get(_LEGACY_NOTIFICATION_SERVICE, ""),
        }
    if options and CONF_PUMPS not in options and CONF_POWER_SENSOR in options:
        options = {}

    target = ""
    for source in (options, data):
        if source.get(CONF_NOTIFICATION_TARGET):
            target = source[CONF_NOTIFICATION_TARGET]
            break
        if source.get(_LEGACY_NOTIFICATION_SERVICE):
            target = source[_LEGACY_NOTIFICATION_SERVICE]
            break

    for source in (data, options):
        pumps = source.get(CONF_PUMPS)
        if pumps is None:
            continue
        cleaned = {}
        for pump_id, pump in pumps.items():
            # Version 2 kept the notification service on each pump.
            if not target and pump.get(_LEGACY_NOTIFICATION_SERVICE):
                target = pump[_LEGACY_NOTIFICATION_SERVICE]
            cleaned[pump_id] = _clean_pump(pump)
        source[CONF_PUMPS] = cleaned

    for source in (data, options):
        source.pop(_LEGACY_NOTIFICATION_SERVICE, None)

    data[CONF_NOTIFICATION_TARGET] = normalize_notify_target(target)
    data.setdefault(CONF_HISTORY_DAYS, DEFAULT_HISTORY_DAYS)
    data.setdefault(CONF_MAX_HISTORY_CYCLES, DEFAULT_MAX_HISTORY_CYCLES)
    if options:
        options[CONF_NOTIFICATION_TARGET] = data[CONF_NOTIFICATION_TARGET]
    return data, options


async def async_send_test_notification(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Send a test message to the integration-wide notification target."""
    target = get_notification_target(entry)
    if not target:
        _LOGGER.warning("No Sump Pump Monitor notification target is configured")
        return False
    return await async_send_notification(
        hass,
        target,
        "Sump Pump Monitor Test",
        "Sump Pump Monitor test notification.",
    )
