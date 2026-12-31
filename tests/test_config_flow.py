"""Config and options flow tests."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.sump_pump_monitor.const import (
    CONF_MAX_RUN_SECONDS,
    CONF_NAME,
    CONF_NOTIFICATION_TARGET,
    CONF_POWER_SENSOR,
    CONF_POWER_SWITCH,
    CONF_PUMP_ID,
    CONF_PUMPS,
    DOMAIN,
)

from .conftest import PUMP_ID, POWER, SWITCH, make_entry, setup_entry


async def test_user_flow_without_optional_fields(hass):
    """Optional switch and notification target can be left blank."""
    hass.states.async_set(POWER, "0", {"device_class": "power", "unit_of_measurement": "W"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_NAME: "Main Pump", CONF_POWER_SENSOR: POWER}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    pump = next(iter(result["data"][CONF_PUMPS].values()))
    assert CONF_POWER_SWITCH not in pump
    assert result["data"][CONF_NOTIFICATION_TARGET] == ""


async def test_user_flow_accepts_legacy_notify_service(hass):
    hass.states.async_set(POWER, "0", {"device_class": "power", "unit_of_measurement": "W"})
    hass.services.async_register("notify", "mobile_app_phone", lambda call: None)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Main Pump",
            CONF_POWER_SENSOR: POWER,
            CONF_NOTIFICATION_TARGET: "notify.mobile_app_phone",
        },
    )
    assert result["data"][CONF_NOTIFICATION_TARGET] == "notify.mobile_app_phone"


async def test_options_menu(hass):
    """Pump entities are changed with the device's dropdowns; no edit step."""
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    entry = make_entry()
    await setup_entry(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == [
        "add_pump", "rename_pump", "remove_pump", "notification",
        "test_notification", "history",
    ]


async def test_rename_pump(hass):
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    entry = make_entry(**{CONF_MAX_RUN_SECONDS: 300.0})
    coordinator = await setup_entry(hass, entry)
    now = dt_util.utcnow().timestamp()
    coordinator.state["history"] = [
        {"start": now - 60, "end": now - 50, "duration": 10.0,
         "average_power": 300, "peak_power": 300}
    ]
    entity_ids = {
        e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    }

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "rename_pump"}
    )
    assert result["step_id"] == "rename_pump"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_PUMP_ID: PUMP_ID, CONF_NAME: "   "}
    )
    assert result["errors"] == {CONF_NAME: "name_required"}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_PUMP_ID: PUMP_ID, CONF_NAME: "Basement Pump"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    pump = entry.options[CONF_PUMPS][PUMP_ID]
    assert pump[CONF_NAME] == "Basement Pump"
    assert pump[CONF_POWER_SENSOR] == POWER
    assert pump[CONF_POWER_SWITCH] == SWITCH
    assert pump[CONF_MAX_RUN_SECONDS] == 300.0

    # Reloaded: the device and alerts use the new name; history and IDs are kept.
    coordinator = hass.data[DOMAIN][entry.entry_id][PUMP_ID]
    assert coordinator.name == "Basement Pump"
    assert len(coordinator.history) == 1
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, PUMP_ID)})
    assert device.name == "Basement Pump"
    assert {
        e.entity_id for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    } == entity_ids


async def test_cannot_select_own_entity(hass):
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    entry = make_entry()
    await setup_entry(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "add_pump"}
    )
    # The integration's own entities are excluded by the selector.
    selector_config = result["data_schema"].schema[CONF_POWER_SWITCH].config
    assert "switch.main_pump_power_monitor_control" in selector_config["exclude_entities"]
