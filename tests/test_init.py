"""Setup, migration and cleanup tests."""
from __future__ import annotations

from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sump_pump_monitor.const import (
    CONF_NOTIFICATION_TARGET,
    CONF_PUMPS,
    DOMAIN,
)

from .conftest import POWER, SWITCH, make_entry, setup_entry


async def test_migrate_v1(hass):
    hass.states.async_set(POWER, "0")
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        title="Main Pump",
        data={
            "name": "Main Pump",
            "power_sensor": POWER,
            "running_watts": 40.0,
            "notification_service": "mobile_app_phone",
            "alert_multiplier": 2.0,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.version == 4
    pump = next(iter(entry.data[CONF_PUMPS].values()))
    assert pump == {"name": "Main Pump", "power_sensor": POWER, "running_watts": 40.0}
    assert entry.data[CONF_NOTIFICATION_TARGET] == "notify.mobile_app_phone"


async def test_migrate_v2(hass):
    hass.states.async_set(POWER, "0")
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        title="Sump Pump Monitor",
        data={
            CONF_PUMPS: {
                "abc": {
                    "pump_id": "abc",
                    "name": "Main Pump",
                    "power_sensor": POWER,
                    "notification_service": "notify.mobile_app_phone",
                }
            }
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.version == 4
    assert entry.data[CONF_PUMPS]["abc"] == {"name": "Main Pump", "power_sensor": POWER}
    assert entry.data[CONF_NOTIFICATION_TARGET] == "notify.mobile_app_phone"


async def test_removed_pump_device_is_cleaned_up(hass):
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    entry = make_entry()
    await setup_entry(hass, entry)
    registry = dr.async_get(hass)
    stale = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "removed_pump")}
    )
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get(stale.id) is None
    assert registry.async_get_device(identifiers={(DOMAIN, "pump1")}) is not None


async def test_entity_names_include_device(hass):
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    await setup_entry(hass, make_entry())
    assert hass.states.get("sensor.main_pump_power") is not None
    assert hass.states.get("binary_sensor.main_pump_running") is not None
