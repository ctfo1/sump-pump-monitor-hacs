"""Shared fixtures."""
from __future__ import annotations

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sump_pump_monitor.const import (
    CONF_HISTORY_DAYS,
    CONF_MAX_HISTORY_CYCLES,
    CONF_NAME,
    CONF_NOTIFICATION_TARGET,
    CONF_POWER_SENSOR,
    CONF_POWER_SWITCH,
    CONF_PUMPS,
    DOMAIN,
)

PUMP_ID = "pump1"
POWER = "sensor.plug_power"
SWITCH = "switch.plug"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading the integration from custom_components."""
    yield


def make_entry(target: str = "", with_switch: bool = True, **pump_extra) -> MockConfigEntry:
    pump = {CONF_NAME: "Main Pump", CONF_POWER_SENSOR: POWER, **pump_extra}
    if with_switch:
        pump[CONF_POWER_SWITCH] = SWITCH
    return MockConfigEntry(
        domain=DOMAIN,
        version=4,
        title="Sump Pump Monitor",
        data={
            CONF_PUMPS: {PUMP_ID: pump},
            CONF_NOTIFICATION_TARGET: target,
            CONF_HISTORY_DAYS: 90,
            CONF_MAX_HISTORY_CYCLES: 2000,
        },
    )


async def setup_entry(hass, entry):
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return hass.data[DOMAIN][entry.entry_id][PUMP_ID]
