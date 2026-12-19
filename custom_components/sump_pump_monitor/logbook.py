"""Describe Sump Pump Monitor cycle events for the logbook."""
from __future__ import annotations

from collections.abc import Callable

from homeassistant.components.logbook import LOGBOOK_ENTRY_MESSAGE, LOGBOOK_ENTRY_NAME
from homeassistant.core import Event, HomeAssistant, callback

from .const import DOMAIN, EVENT_CYCLE_COMPLETED


def describe_cycle(data: dict) -> str:
    """Return a one-line description of a completed cycle."""
    parts = ["completed a"]
    duration = data.get("duration")
    parts.append(f"{duration} s cycle" if duration is not None else "cycle")
    details = []
    if data.get("average_power") is not None:
        details.append(f"averaging {data['average_power']:g} W")
    if data.get("peak_power") is not None:
        details.append(f"peak {data['peak_power']:g} W")
    message = " ".join(parts)
    if details:
        message += " " + ", ".join(details)
    return message


@callback
def async_describe_events(
    hass: HomeAssistant,
    async_describe_event: Callable[[str, str, Callable[[Event], dict[str, str]]], None],
) -> None:
    """Register a description for each completed pump cycle."""

    @callback
    def async_describe_cycle(event: Event) -> dict[str, str]:
        return {
            LOGBOOK_ENTRY_NAME: event.data.get("pump_name") or "Sump pump",
            LOGBOOK_ENTRY_MESSAGE: describe_cycle(event.data),
        }

    async_describe_event(DOMAIN, EVENT_CYCLE_COMPLETED, async_describe_cycle)
