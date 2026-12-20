"""Config and options flow tests."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

from custom_components.sump_pump_monitor.const import (
    CONF_NAME,
    CONF_NOTIFICATION_TARGET,
    CONF_POWER_SENSOR,
    CONF_POWER_SWITCH,
    CONF_PUMPS,
    DOMAIN,
)

from .conftest import POWER, SWITCH, make_entry, setup_entry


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


async def test_options_menu_has_no_edit_step(hass):
    """Pump entities are changed with the device's dropdowns instead."""
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    entry = make_entry()
    await setup_entry(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == ["add_pump", "remove_pump", "notification", "history"]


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
