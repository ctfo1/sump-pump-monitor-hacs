"""Config and options flow tests."""
from __future__ import annotations

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType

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


async def test_edit_pump_keeps_device_thresholds(hass):
    hass.states.async_set(POWER, "0")
    hass.states.async_set(SWITCH, "on")
    hass.states.async_set("sensor.other_power", "0", {"device_class": "power"})
    entry = make_entry(**{CONF_MAX_RUN_SECONDS: 300.0})
    await setup_entry(hass, entry)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.MENU
    assert "edit_pump" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "edit_pump"}
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_PUMP_ID: PUMP_ID}
    )
    assert result["step_id"] == "edit_pump_details"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_NAME: "Renamed", CONF_POWER_SENSOR: "sensor.other_power"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    pump = entry.options[CONF_PUMPS][PUMP_ID]
    assert pump[CONF_NAME] == "Renamed"
    assert pump[CONF_POWER_SENSOR] == "sensor.other_power"
    assert pump[CONF_MAX_RUN_SECONDS] == 300.0
    assert CONF_POWER_SWITCH not in pump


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
